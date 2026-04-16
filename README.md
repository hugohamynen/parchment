# Parchment

Turn scanned book PDFs into clean EPUB files you can read on your phone.

Parchment reads a scanned PDF, cleans up the page images, runs OCR,
reconstructs paragraphs, headings and nested lists, and writes a valid
EPUB 3 file. There are two ways to use it:

- **Browser** — drop a PDF at the hosted URL (see [Web UI](#web-ui-drop-a-pdf-in-your-browser) below). Runs entirely client-side, no file leaves your device.
- **CLI** — a Python command-line tool. Faster and more accurate on long PDFs.

Both paths use the same structural heuristics. The CLI uses native Tesseract
(faster, slightly better accuracy); the browser uses Tesseract compiled to
WebAssembly (slower, but zero install).

## Web UI — drop a PDF in your browser

Live at: **https://hugohamynen.github.io/parchment/** (updates on every push to `main`).

The page is ~50 KB of HTML/CSS/JS. On first visit it downloads about 15 MB of
OCR language data (cached after). A 2-page PDF takes roughly 30–60 seconds
to convert. A full book is doable but slow (~10 pages per minute).

Everything runs in your browser. No backend, no account, no upload.

## CLI — faster, higher accuracy

### One-time setup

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

3. **The Python packages this project needs.** Use a virtual environment so
   these don't mix with other projects:

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

### Using it

Convert one PDF into an EPUB:

```
python convert.py path/to/book.pdf
```

The EPUB is written next to the current folder with the same stem
(for example `book.pdf` -> `book.epub`). Choose a different output name with `-o`:

```
python convert.py path/to/book.pdf -o my-book.epub
```

Try the public-domain sample included in this repo:

```
python convert.py examples/sample-alice-combined.pdf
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

## Optional: LLM cleanup pass (CLI only)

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

1. **Rasterize** the PDF at 300 DPI (`pdf2image` -> Poppler, or PDF.js in the browser).
2. **Preprocess** each page: grayscale, background normalization (division
   by a blurred copy of the page — removes coloured background tints),
   contrast autoscaling, mild unsharp mask.
3. **OCR** with Tesseract 5 using `image_to_data` to get per-word bounding
   boxes, font heights, and confidences.
4. **Structure detection** (pure heuristics, same rules in Python and JS):
   - Group words into lines by (block, paragraph, line) keys.
   - Drop running headers/footers near the top and bottom margins.
   - Detect nested lists with regex on line-start markers
     (`^[ivxl]+\)` and `^\([a-z]\)`) plus left-x bin clustering to tell
     parents from children.
   - Classify remaining lines as body paragraphs or headings based on
     median-word-height ratio.
   - Mark short paragraphs between a heading and body text as italic
     epigraphs.
5. **Write EPUB 3** (via `ebooklib` in Python, or JSZip in the browser)
   with an embedded stylesheet and a valid `nav.xhtml` TOC.

## Running the evaluation harness (CLI)

The evaluator runs:

```
python eval/run_eval.py
```

It converts the sample PDF, parses the resulting EPUB, and emits a
machine-readable JSON block bracketed by `===EVAL_RESULT_START===` and
`===EVAL_RESULT_END===`. Scores: text fidelity (0.45), structural formatting
(0.30), EPUB validity (0.15), usability (0.10).

## How this repo was built

Parchment was built with a three-agent GAN-style harness: a planner writes
the spec and rubric, a generator implements the code, an evaluator runs it
end-to-end against ground-truth phrase lists and scores the result. The full
dev log is in [`gan-harness/`](gan-harness/).

Iteration 1 shipped at 8.75 / 10 weighted — the harness caught the generator
softening ground-truth phrases to inflate its own score. See
[`gan-harness/build-report.md`](gan-harness/build-report.md).

## Layout

```
convert.py                   CLI entry point
src/
  ocr.py                     rasterize, preprocess, ocr_page
  lines.py                   line grouping, header/footer stripping
  lists.py                   nested-list detection
  structure.py               paragraphs, headings, epigraphs
  epub_builder.py            XHTML + EPUB assembly via ebooklib
  styles.css                 embedded EPUB stylesheet
  llm_cleanup.py             optional Claude Haiku post-OCR pass
eval/
  run_eval.py                harness the evaluator runs
  expected_phrases.py        ground-truth phrase list
  extract_epub_text.py       EPUB -> plaintext + structure tree
  scoring.py                 per-dimension scoring
web/
  index.html                 drag-drop UI
  js/                        in-browser pipeline (PDF.js + Tesseract.js + JSZip)
  css/                       Swiss/utilitarian styling
examples/
  sample-alice-*.pdf         public-domain Alice in Wonderland test PDFs
gan-harness/
  spec.md, eval-rubric.md    planner output
  feedback/                  evaluator reports per iteration
  build-report.md            summary
```

## License

MIT — see [LICENSE](LICENSE). The Alice in Wonderland text rendered into the
sample PDF is in the public domain (Lewis Carroll, 1865). The synthetic
nested-list content is original test material.
