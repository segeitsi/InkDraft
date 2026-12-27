# InkDraft

InkDraft turns typed text and photos of Russian text into handwritten pages on Windows x64 and macOS. You can use custom fonts, add tables and formulas, and export each page as a PNG.

## Getting started

Select **Code → Download ZIP** on GitHub and extract the entire archive. The first launch requires an internet connection to install Python 3.12 and the project dependencies.

- **Windows** — Double-click `Запустить на Windows.cmd` (Run on Windows).
- **macOS** — Double-click `InkDraft.command`. If the file lost its executable permission during extraction, open Terminal in the project folder and run `bash "InkDraft.command"`.

## Using the editor

Type your text or paste an image from the clipboard. Choose a TTF or OTF font, or import your own handwriting from photos.

To import handwriting, use sample sheets with five green boxes per row. Write the same character five times, once in each box. Use one row per character and follow this order.

1. **Sheet 1** — Lowercase Russian letters in alphabetical order, with **ё** immediately after **е**.
2. **Sheet 2** — Uppercase Russian letters in the same order.
3. **Sheet 3** — Digits and punctuation in this order `0123456789.,!?-:;()"`.

For sample table and formula syntax, see [example.txt](example.txt).

To align your writing with the grid, choose **В клетку** (every row) or **Через одну** (every other row). InkDraft saves each page as a separate PNG file.

## Text recognition

InkDraft runs optical character recognition (OCR) locally using [PP-OCRv6 Small Cyrillic by Metrika Labs](https://huggingface.co/metrika-labs/PP-OCRv6_small_rec_cyrillic_onnx). The model is distributed under the [Apache License 2.0](handwriting.LICENSE). See the [attribution notice](handwriting.NOTICE).
