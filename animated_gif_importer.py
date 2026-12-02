# SPDX-License-Identifier: GPL-3.0-or-later
"""Import animated GIFs as reference planes in the IngeTrazo viewport."""
from __future__ import annotations

import traceback
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QPointF
from PySide6.QtGui import QMovie, QPainter, QPolygonF, QTransform, QVector3D
from PySide6.QtWidgets import (
    QFileDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:
    from core.history import SnapshotImport
    from core.image_plane import IMAGE_LAYER, ImagePlane, image_aspect
    from core.layers import Layer
    CORE_OK = True
    CORE_ERROR = None
except ImportError as exc:
    CORE_OK = False
    CORE_ERROR = exc


PLUGIN_NAME = "Animated GIF Importer"
IMAGE_NAME_PREFIX = "Animated GIF: "


class _Playback:
    def __init__(self, image, movie):
        self.image = image
        self.movie = movie


def _is_plugin_gif(image) -> bool:
    path = str(getattr(image, "path", ""))
    if Path(path).suffix.lower() != ".gif":
        return False
    name = str(getattr(image, "name", ""))
    return (name.startswith(IMAGE_NAME_PREFIX)
            or float(getattr(image, "opacity", 1.0)) <= 0.0)


def _image_quad(image, viewport):
    corners = image.corners()
    projected = [
        viewport._world_to_pixel(corners[index])
        for index in (3, 2, 1, 0)
    ]
    if any(point is None for point in projected):
        return None
    points = [QPointF(float(point[0]), float(point[1]))
              for point in projected]
    area = sum(
        points[index].x() * points[(index + 1) % 4].y()
        - points[(index + 1) % 4].x() * points[index].y()
        for index in range(4)
    ) * 0.5
    if abs(area) < 1e-4:
        return None
    return points


def _plane_transform(image, viewport, width: int, height: int):
    destination = _image_quad(image, viewport)
    if destination is None:
        return None
    source = QPolygonF([
        QPointF(0.0, 0.0),
        QPointF(float(width), 0.0),
        QPointF(float(width), float(height)),
        QPointF(0.0, float(height)),
    ])
    return QTransform.quadToQuad(source, QPolygonF(destination))


class AnimatedGifPanel:
    def __init__(self, app):
        self.app = app
        self.widget = QWidget()
        self._playing = True
        self._playbacks = {}
        self._build_ui()
        self.app.add_overlay(self._draw_animations)
        self.app.on_document_changed(self._document_changed)
        if hasattr(self.app, "on_document_closed"):
            self.app.on_document_closed(self._document_closed)
        self._sync_scene(self.app.scene)

    def _build_ui(self):
        layout = QVBoxLayout(self.widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        intro = QLabel(
            "Import a GIF as an animated reference image in the 3D viewport. "
            "The plane is centered on the current view target and faces the "
            "camera; place or resize it with the image-plane tools.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        row = QHBoxLayout()
        row.addWidget(QLabel("Width"))
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0.001, 100000.0)
        self.width_spin.setDecimals(3)
        self.width_spin.setSingleStep(0.25)
        self.width_spin.setValue(2.0)
        self.width_spin.setSuffix(" m")
        row.addWidget(self.width_spin, 1)
        layout.addLayout(row)

        self.import_button = QPushButton("Import GIF to viewport…")
        self.import_button.clicked.connect(self._choose_gif)
        layout.addWidget(self.import_button)

        self.play_button = QPushButton("Pause animation")
        self.play_button.clicked.connect(self._toggle_playback)
        layout.addWidget(self.play_button)

        self.status = QLabel("GIF animations play in the 3D viewport.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)

    def _choose_gif(self):
        path, _ = QFileDialog.getOpenFileName(
            self.widget, "Import animated GIF", "",
            "GIF images (*.gif *.GIF)")
        if path:
            self.import_gif(path)

    def import_gif(self, path: str):
        movie = QMovie(path)
        if not movie.isValid():
            detail = movie.lastErrorString() or "Qt could not decode this GIF."
            movie.stop()
            QMessageBox.warning(
                self.widget, PLUGIN_NAME,
                f"Could not read the selected GIF:\n{detail}")
            return
        movie.stop()

        try:
            aspect, pixel_width, pixel_height = image_aspect(path)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(
                self.widget, PLUGIN_NAME,
                f"Could not read the GIF dimensions:\n{exc}")
            return
        if pixel_width <= 0 or pixel_height <= 0:
            QMessageBox.warning(
                self.widget, PLUGIN_NAME,
                "The selected GIF has no readable image dimensions.")
            return

        viewport = self.app.viewport
        camera = viewport.camera
        right = QVector3D(camera.right_vector()).normalized()
        forward = QVector3D(camera.forward()).normalized()
        up = QVector3D.crossProduct(right, forward)
        if (getattr(camera, "two_point", False)
                and getattr(camera, "perspective", False)):
            up = QVector3D(0.0, 0.0, 1.0)
        if up.lengthSquared() < 1e-12 or right.lengthSquared() < 1e-12:
            QMessageBox.warning(
                self.widget, PLUGIN_NAME,
                "The current camera orientation cannot define an image plane.")
            return
        up.normalize()

        width = self.width_spin.value()
        u = right * width
        v = up * (width * aspect)
        origin = QVector3D(camera.target) - (u + v) * 0.5
        name = f"{IMAGE_NAME_PREFIX}{Path(path).name} [{uuid4().hex[:8]}]"
        image = ImagePlane(
            str(Path(path).resolve()), origin, u, v,
            aspect=aspect, name=name, opacity=0.0, layer=IMAGE_LAYER)

        scene = self.app.scene
        if not hasattr(scene, "image_planes"):
            QMessageBox.critical(
                self.widget, PLUGIN_NAME,
                "This IngeTrazo version does not support reference image planes.")
            return

        def mutate(target_scene):
            if not any(getattr(layer, "name", None) == IMAGE_LAYER
                       for layer in (getattr(target_scene, "layers", ()) or ())):
                target_scene.layers.append(Layer(IMAGE_LAYER))
            target_scene.image_planes.append(image)
            target_scene.version = getattr(target_scene, "version", 0) + 1

        try:
            viewport.history.execute(SnapshotImport(mutate))
            error = getattr(viewport.history, "last_error", None)
            if error:
                raise RuntimeError(
                    f"IngeTrazo could not add the GIF image plane: {error}")
            notify = getattr(viewport, "notify_scene_changed", None)
            if callable(notify):
                notify()
            viewport.update()
            self._sync_scene(scene)
            self.status.setText(
                f"Imported {Path(path).name} ({pixel_width} × "
                f"{pixel_height} px).")
        except (RuntimeError, ValueError, OSError) as exc:
            traceback.print_exc()
            QMessageBox.warning(self.widget, PLUGIN_NAME, str(exc))

    def _document_changed(self):
        scene = self.app.scene
        self._sync_scene(scene)
        self.app.viewport.update()

    def _document_closed(self, scene):
        records = self._playbacks.pop(id(scene), {})
        for playback in records.values():
            playback.movie.stop()

    def _sync_scene(self, scene):
        scene_key = id(scene)
        records = self._playbacks.setdefault(scene_key, {})
        images = [image for image in (getattr(scene, "image_planes", ()) or ())
                  if _is_plugin_gif(image)]
        wanted = {id(image): image for image in images}

        for key, playback in list(records.items()):
            if wanted.get(key) is not playback.image:
                playback.movie.stop()
                del records[key]

        errors = []
        for image in images:
            key = id(image)
            if key in records:
                continue
            movie = QMovie(str(image.path))
            if not movie.isValid():
                errors.append(
                    f"{getattr(image, 'name', 'GIF')}: "
                    f"{movie.lastErrorString() or 'cannot decode GIF'}")
                movie.stop()
                continue
            playback = _Playback(image, movie)
            records[key] = playback
            movie.frameChanged.connect(
                lambda _frame, target_scene=scene:
                self._request_view_update(target_scene))
            movie.start()
            if not self._playing:
                movie.setPaused(True)

        if scene is self.app.scene:
            if errors:
                self.status.setText("Could not animate: " + "; ".join(errors))
            elif images:
                self.status.setText(
                    f"Animating {len(records)} GIF image plane(s) in the viewport.")
            else:
                self.status.setText("GIF animations play in the 3D viewport.")

    def _request_view_update(self, scene):
        if scene is self.app.scene:
            self.app.viewport.update()

    def _toggle_playback(self):
        self._playing = not self._playing
        self.play_button.setText(
            "Pause animation" if self._playing else "Resume animation")
        for records in self._playbacks.values():
            for playback in records.values():
                if self._playing:
                    playback.movie.setPaused(False)
                else:
                    playback.movie.setPaused(True)
        self.app.viewport.update()

    @staticmethod
    def _layer_is_visible(scene, image):
        layer_name = getattr(image, "layer", None)
        if not layer_name:
            return True
        for layer in getattr(scene, "layers", ()) or ():
            if getattr(layer, "name", None) == layer_name:
                return bool(getattr(layer, "visible", True))
        return True

    def _draw_animations(self, viewport, painter):
        scene = viewport.scene
        records = self._playbacks.get(id(scene), {})
        for playback in tuple(records.values()):
            image = playback.image
            if not self._layer_is_visible(scene, image):
                continue
            pixmap = playback.movie.currentPixmap()
            if pixmap.isNull():
                continue
            transform = _plane_transform(
                image, viewport, pixmap.width(), pixmap.height())
            if transform is None:
                continue
            painter.save()
            painter.setRenderHint(
                QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.setTransform(transform)
            painter.drawPixmap(QPointF(0.0, 0.0), pixmap)
            painter.restore()


def setup(app):
    if not CORE_OK:
        QMessageBox.critical(
            None, PLUGIN_NAME,
            f"IngeTrazo image-plane support is unavailable: {CORE_ERROR}")
        return
    try:
        panel = AnimatedGifPanel(app)
        dock = app.add_panel(
            PLUGIN_NAME, panel.widget, name="animated_gif_importer")
        app.add_menu_action(
            "Import Animated GIF…", panel._choose_gif,
            tip="Import and animate a GIF reference image in the viewport.")
        app.add_menu_action(
            "Animated GIF Importer…",
            lambda: app.show_panel(dock),
            tip="Show controls for animated GIF reference images.")
    except Exception:
        traceback.print_exc()
        QMessageBox.critical(
            None, PLUGIN_NAME,
            "Could not load the plugin.\n" + traceback.format_exc())
