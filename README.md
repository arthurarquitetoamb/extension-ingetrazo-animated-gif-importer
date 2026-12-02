# Animated GIF Importer

**Animated GIF Importer** adds animated GIF reference images to the IngeTrazo 3D viewport.

**Tested with IngeTrazo 0.6.4.2.**

![Animated projection of a rotating 4D hypercube](animated_tesseract.gif)

For the preview to appear on GitHub, keep `animated_tesseract.gif` in the same folder as this README and include both files in the repository.

## Features

- Import `.gif` files as reference image planes in the viewport.
- Preserve the GIF's aspect ratio and set its width in metres.
- Place the image at the current camera target, facing the current view.
- Play, pause, and resume imported GIF animations.
- Keep each image as a native IngeTrazo reference plane, not mesh geometry.
- Store the GIF with the image plane so it can travel with an IngeTrazo `.igz` document.
- Use IngeTrazo's image-plane tools to position or resize the image.

GIF decoding uses Qt's built-in `QMovie`; no additional Python packages are required.

## Installation

1. Copy `animated_gif_importer.py` into the IngeTrazo plugins folder:

   ```text
   %APPDATA%\ingetrazo\plugins\
   ```

2. Restart IngeTrazo.

## Usage

1. Open **Extensions > Animated GIF Importer…** to show the plugin panel.
2. Set the desired **Width** in metres.
3. Click **Import GIF to viewport…** and choose a `.gif` file.
4. The image is added to the **Images** layer and starts playing in the viewport.
5. Use **Pause animation** or **Resume animation** to control playback.

You can also open **Extensions > Import Animated GIF…** to select a GIF directly. The imported image is centered on the current view target and oriented toward the camera. Use IngeTrazo's image-plane tools to move or resize it afterward.

## License

Licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See the [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html).

