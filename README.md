# Parchment

Turn scanned book PDFs into clean EPUB files you can read on your phone.

Parchment reads a scanned PDF, cleans up the page images, runs OCR,
reconstructs paragraphs, headings and nested lists, and writes a valid
EPUB 3 file. It runs offline by default.

## What you need first (one-time setup)

1. **Python 3.9 or newer.** On macOS you probably already have it:

   ```
   python3 --version
   ```

2. **Two system tools.** Install them with Homebrew:

   ```
   brew install tesseract poppler
   ```

   - `tesseract` is the OCR engine (reads text from page images).
   - `poppler` lets Python turn PDF pages into images (`pdf2image` uses
     `pdftoppm` under the hood).

3. **The Python packages this project needs.** It's a good idea to use a
   virtual environment so these don't mix with other projects:

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

## How to use it

Convert one PDF into an EPUB:

```
python convert.py path/to/book.pdf
```

The EPUB is written next to the current folder with the same stem
(for example `book.pdf` -> `book.epub`). Choose a different output name with `-o`:

```
python convert.py path/to/book.pdf -o my-book.epub
```

Try the sample pages included in this repo:

```
python convert.py examples/sample-page-76.pdf
python convert.py examples/sample-chapter-8.pdf
```

You'll see a short progress log per stage, then an `.epub` file in the current
folder. Double-click it to open in Apple Books, or import it into Calibre.

### What the flags mean

```
python convert.py --help
```

- `-o, --output PATH`      Where to write the EPUB.
- `--dpi N`                Rasterization resolution. Default 300. Try 400
                          if the output text looks mangled.
- `--lang CODE`            Tesseract language code. Default `eng`. Use
                          `eng+deu` for mixed English/German.
- `--ocr-engine ENGINE`    `tesseract` (default) or `vision` (macOS Apple
                          Vision, stretch feature — not yet implemented).
- `--llm-cleanup`          Optional post-OCR cleanup via Claude Haiku.
                          Requires the `ANTHROPIC_API_KEY` environment
                          variable. See below.
- `--title STRING`         Override the book title in the EPUB metadata.

## If something goes wrong

- **`tesseract: command not found`** -> run `brew install tesseract`.
- **`Unable to get page count. Is poppler installed?`** -> run
  `brew install poppler`.
- **Output text looks garbled** -> try a higher DPI: `--dpi 400`.
- **Output has no chapter titles** -> the source's font sizes may be very
  uniform. The detection uses a font-size ratio; a `--force-heading` flag
  is on the roadmap.
- **I see warnings from `ebooklib`** -> harmless; they come from its XHTML
  sanitizer and do not affect the EPUB.

## Optional: LLM cleanup pass

If you have an Anthropic API key, you can enable a post-OCR cleanup that
fixes common OCR mistakes (`rn` -> `m`, `0` -> `o`) without changing
meaning or structure:

```
export ANTHROPIC_API_KEY=sk-ant-...
python convert.py book.pdf --llm-cleanup
```

This is off by default and costs a few cents per book. The base converter
works fine without it.

## What Parchment does not do

- Images, figures, or photographs (text only).
- Tables (rendered as best-effort paragraphs; no `<table>` emission).
- Footnotes and endnotes (rendered inline).
- Mathematical equations.
- Multi-column layouts beyond single-column scans.
- Right-to-left scripts.
- Digital (text-layer) PDFs — those should go through a different tool
  like `pdftotext`.

## How the pipeline works

1. **Rasterize** the PDF at 300 DPI (`pdf2image` -> Poppler).
2. **Preprocess** each page: grayscale, background normalization (division
   by a blurred copy of the page — removes peach / grey panel tints),
   contrast autoscaling, mild unsharp mask.
3. **OCR** with Tesseract 5 using `image_to_data` to get per-word bounding
   boxes, font heights, and confidences.
4. **Structure detection** (pure Python heuristics):
   - Group words into lines by (block, paragraph, line) keys.
   - Drop running headers/footers near the top and bottom margins.
   - Detect nested lists with regex on line-start markers
     (`^[ivxl]+\)` and `^\([a-z]\)`) plus left-x bin clustering to tell
     parents from children.
   - Classify remaining lines as body paragraphs or headings based on
     median-word-height ratio.
   - Mark short paragraphs between a heading and body text as italic
     epigraphs.
5. **Write EPUB 3** via `ebooklib` with an embedded stylesheet and a
   valid `nav.xhtml` TOC.

## Running the evaluation harness

The evaluator runs:

```
python eval/run_eval.py
```

It converts both sample PDFs, parses the resulting EPUBs, and emits a
machine-readable JSON block bracketed by `===EVAL_RESULT_START===` and
`===EVAL_RESULT_END===`. Scores: text fidelity (0.45), structural formatting
(0.30), EPUB validity (0.15), usability (0.10).

## Layout

```
convert.py                   CLI entry point
src/
  ocr.py                     rasterize, preprocess, ocr_page
  structure.py               paragraphs, headings, nested lists, epigraphs
  epub_builder.py            XHTML + EPUB assembly via ebooklib
  styles.css                 embedded EPUB stylesheet
eval/
  run_eval.py                harness the evaluator runs
  expected_phrases.py        ground-truth phrase lists
  extract_epub_text.py       EPUB -> plaintext + structure tree
examples/
  sample-page-76.pdf         nested-list test case
  sample-chapter-8.pdf       chapter opener, epigraph test case
```
