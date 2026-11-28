# Legacy: Img-To-Txt 1.x

This folder keeps the original **Img-To-Txt** app for reference. Quarry 2.0 replaced it
and nothing in Quarry imports or runs these files.

| File | What it is |
|---|---|
| `img_to_txt.py` | The original app (formerly `Main.py` at the repository root): a 119-line Tkinter window with *Select Folder*, *Select Files* and *Process Images* buttons. Each image is converted to greyscale with OpenCV and passed to `pytesseract.image_to_string`. |
| `extracted_text.sample.txt` | A sample of what it produced (formerly `extracted_text.txt` at the root). |

## What it did

1. You picked a folder, or one or more `.png` / `.jpg` / `.jpeg` files.
2. It ran Tesseract on each image with default settings.
3. It wrote every result into a single `extracted_text.txt` in the current working
   directory, one block per image:

   ```
   --- <file name> ---
   <recognized text>

   ```

   Images it couldn't read were written as `Error reading image.`

## The same thing in Quarry

`quarry extract` without `-f` writes that same file:

```sh
quarry extract path/to/screenshots          # -> ./extracted_text.txt
quarry extract a.png b.jpg -o out/          # -> out/extracted_text.txt
```

In the desktop app, pick **Classic (original Img-To-Txt format)** in the export dialog.

Quarry uses the same layout: a `--- name ---` header, the text and a blank line for each
file, and `Error reading image.` for files that fail. A few differences remain:

- **Text.** Quarry runs its own pipeline: image clean-up, a choice of engine and
  reading-order sorting. Recognized text can differ from what the old script produced.
  Quarry also trims Tesseract's trailing newline, so each entry is followed by one blank
  line and not two. For output closest to the original, run
  `quarry extract <folder> --engine tesseract --enhance none`.
- **Order.** Files are processed in natural sort order. The old script used whatever
  order `os.listdir` returned.
- **Inputs.** Quarry also reads TIFF, WEBP, BMP, GIF, PNM and PDF files, so a mixed folder
  can produce more entries.
- **Library.** Results are also saved to Quarry's local library unless you pass
  `--no-library`.

## Running the original

The script is unchanged apart from one 2026 fix: the hardcoded Windows Tesseract path is
now optional, and the file-dialog filter works on macOS and Linux. To run it:

```sh
pip install pytesseract pillow opencv-python   # plus a Tesseract install
python legacy/img_to_txt.py
```

It writes `extracted_text.txt` to the directory you run it from.

Original author: [Yassine Ben Zriouil](https://github.com/YassineBenZriouil).
