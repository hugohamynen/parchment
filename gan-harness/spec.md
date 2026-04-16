# Product Specification: Parchment — Scanned-PDF-to-EPUB Converter

> Generated from brief: "Build a drop-in PDF-to-EPUB converter for scanned book pages with high-quality OCR and structural reconstruction (paragraphs, chapter titles, nested lists with roman numerals and lettered sub-items). Text-only EPUB. Primary metric: text fidelity + correct formatting. End-to-end evaluation loop against sample PDFs."

---

## Goal

**Parchment** is a small, focused command-line tool that turns scanned book PDFs into clean, readable EPUB 3 files. It handles the messy reality of scanned pages — varied paper tones, slightly skewed scans, mixed fonts — and reconstructs the structure a reader actually cares about: paragraphs that flow correctly, chapter titles that become real `<h1>` headings, and nested lists that preserve their hierarchy (roman-numeral parents `i)`, `ii)`, `iii)` with lettered children `(a)`, `(b)`, `(c)`). It runs offline with Tesseract by default, opens in Apple Books and Calibre, and is evaluated end-to-end against two real sample pages shipped in the repo.

---

## Tech Stack Recommendation

| Concern | Choice | Rationale |
|---|---|---|
| PDF → images | `pdf2image` (wraps Poppler) | De-facto Python standard for rasterizing PDFs. Works on macOS via `brew install poppler`. Gives us PIL images at configurable DPI (300 DPI default — best OCR accuracy / speed tradeoff for book pages). |
| Pre-OCR image cleanup | `Pillow` + `numpy` | Deskew, grayscale conversion, adaptive thresholding. Scanned pages with coloured backgrounds (page 76 has a peach tint, chapter 8 has a grey panel) need background normalization before Tesseract sees them. |
| OCR engine | `pytesseract` → Tesseract 5 | Free, offline, very good on clean book typography. We request **TSV output** (`image_to_data`) so we get per-word bounding boxes, font height, and confidence — essential for structure detection. |
| Structure detection | Pure Python heuristics in `src/structure.py` | Font-size bins (from word bbox heights) → headings vs body. Left-x indent bins → list nesting level. Regex on line-start tokens (`^([ivxl]+)\)\s`, `^\(([a-z])\)\s`) → list marker detection. This is a solved problem if we lean on layout data; no ML needed for MVP. |
| EPUB assembly | `ebooklib` | Mature, writes valid EPUB 3, handles OPF/NCX/nav.xhtml, TOC generation. One dependency, no templating engine needed. |
| CLI | `argparse` (stdlib) | Keeps the dependency graph small. |
| Optional LLM cleanup | Anthropic `claude-3-5-haiku` via `anthropic` SDK, gated on `ANTHROPIC_API_KEY` | Opt-in post-pass that re-flows paragraphs and fixes obvious OCR slips (`rn` → `m`, `0` → `o`). **Strictly optional** — base converter must produce a passing EPUB without it. |

**Stretch / platform-specific**: Apple Vision OCR via the `vision` framework (accessed through `pyobjc`) generally beats Tesseract on scanned text. Leave a hook for it (`--ocr-engine vision`) but do not make it the default — it won't work on Linux CI and adds setup friction for a semi-technical user.

**Deliberately rejected**:
- `ocrmypdf` as the primary pipeline — it's great but it writes back into the PDF, and we need the layout data from OCR to drive structure detection, not just a searchable PDF.
- `PyMuPDF` (fitz) — excellent for digital PDFs, but the brief is explicit that these are **scans**, so text-layer extraction will return nothing useful.
- Heavy layout-analysis models (LayoutParser, Surya) — overkill for single-column book pages, and they balloon install size.

---

## Design Direction (for the CLI + README experience)

A CLI has no "visual design" in the web sense, but the **operator experience** has an aesthetic. Target a **Swiss / utilitarian** feel:

- **Terminal output**: monospace, left-aligned, no ASCII art banners. Progress uses a single updating line per stage (`[1/4] Rasterizing pages... 12/240`). Use `rich` only if it's already pulled in transitively — otherwise plain `print` with carriage returns.
- **Colour in terminal**: reserve bold for stage labels, dim for counters, red only for actual errors. No rainbow gradients. No emoji.
- **README voice**: written for a semi-technical user. Plain English. Explicitly says "if you see this error, run this command." No marketing language, no "blazing fast."
- **Error messages**: every error ends with a concrete next step. `Tesseract not found. Install with: brew install tesseract` — not `TesseractNotFoundError`.

**Anti-slop directives**:
- Do NOT invent logos, mascots, banners, or coloured headers in the README.
- Do NOT generate a "features ✨" section with sparkle emoji.
- Do NOT add a `--verbose` flag that just spams debug logs — if verbose mode exists, it prints **structured stage info**, not a firehose.

---

## Features (prioritized)

### Must-Have (MVP — the eval gates on these)

1. **PDF rasterization** (`src/ocr.py::rasterize`)
   - Accept `input.pdf`, return one PIL `Image` per page at 300 DPI (configurable via `--dpi`).
   - Acceptance: runs on both sample PDFs without error; page count matches PDF page count.

2. **Per-page image preprocessing** (`src/ocr.py::preprocess`)
   - Grayscale + adaptive threshold + mild deskew. Handle the coloured-background scans (page 76 peach tint, chapter 8 grey panel) by normalizing the background before thresholding.
   - Acceptance: output image has near-uniform white background and black text; Tesseract confidence on sample pages is meaningfully higher than on raw images.

3. **OCR with layout data** (`src/ocr.py::ocr_page`)
   - Call `pytesseract.image_to_data(..., output_type=DICT)` to get word-level (`text`, `left`, `top`, `width`, `height`, `conf`, `line_num`, `block_num`, `par_num`).
   - Filter out words with `conf < 30` unless they sit between high-confidence words (gap-filling).
   - Acceptance: all expected ground-truth phrases (see below) appear in the raw OCR output for the two sample pages, allowing ≤1 character error per 50 characters.

4. **Paragraph reconstruction** (`src/structure.py::group_paragraphs`)
   - Group OCR lines into paragraphs using: vertical gap > median line gap × 1.4, OR first-line indent change, OR preceding line ends with terminal punctuation AND next line starts capitalized with indent.
   - Join wrapped lines inside a paragraph with a single space; strip hyphenation at line ends (`equip-\nment` → `equipment`).
   - Acceptance: on page 76, the paragraph "piece of equipment it really was. And this was no common or garden, or even garden-centre, wheelbarrow..." renders as ONE `<p>` in the output XHTML, not five.

5. **Heading detection** (`src/structure.py::classify_blocks`)
   - Compute median word height across the document. Classify blocks with median height ≥ 1.6× body median as `h1`, ≥ 1.25× as `h2`. Short lines (< 60 chars) in large type near top of page are strong heading signals.
   - Acceptance: on chapter-8 page, "8" becomes a chapter number (rendered in the EPUB as a styled `<p class="chapnum">` or `<h1>` prefix), and "In the land of the blind…" becomes an `<h1>` or `<h2>`.

6. **Italic-run detection for epigraphs** (`src/structure.py::detect_italic_blocks`)
   - Use Tesseract's `hOCR` output or a second OCR pass with `-c tessedit_create_hocr=1` to get font-style hints. If unreliable, fall back to a **heuristic**: a paragraph positioned between a heading and body text, shorter than typical body paragraphs, is tagged as an epigraph and wrapped in `<p class="epigraph"><em>...</em></p>`.
   - Acceptance: on chapter-8 page, "Thank you, no — we're quite happy in the gardening market…" is emitted as an italic epigraph block, not merged into the body.

7. **Nested list preservation** (`src/structure.py::detect_lists`)
   - Regex-match line starts for roman numerals `^([ivxl]+)\)\s` and lettered markers `^\(([a-z])\)\s`.
   - Use the word's `left` x-coordinate to determine nesting: parent list items share one x bin, children share another bin further right.
   - Emit as nested `<ol>` with explicit `type="i"` for roman numerals and `type="a"` for lettered sub-lists, OR as semantic `<ol class="roman">` with `<ol class="alpha">` children.
   - Acceptance: on page 76, the output XHTML contains an `<ol>` with three `<li>` items (i, ii, iii) and the i) and iii) items each contain a nested `<ol>` with lettered children in the correct order.

8. **EPUB 3 assembly** (`src/epub_builder.py`)
   - One XHTML file per detected chapter (or per source page if no chapter break detected).
   - Embedded CSS: sane body type (serif for body, sans for headings), indented `<ol>` for lists, styled `.epigraph` and `.chapnum`.
   - Valid `nav.xhtml` TOC listing detected chapter titles.
   - Metadata: title from filename, language `en`, generated UUID identifier.
   - Acceptance: output file opens in Calibre and Apple Books; `epubcheck` reports 0 errors (warnings OK).

9. **CLI entry point** (`convert.py`)
   - Signature: `python convert.py <input.pdf> [-o output.epub] [--dpi 300] [--lang eng] [--ocr-engine tesseract|vision] [--llm-cleanup]`
   - Default output path: `<input-stem>.epub` in cwd.
   - Clear stage progress and a final "Wrote output.epub (N chapters, M paragraphs)" summary line.
   - Acceptance: `python convert.py examples/sample-page-76.pdf` produces `sample-page-76.epub` with no traceback.

### Should-Have (Sprint 2 — lifts the score but not eval-blocking)

10. **Bold run preservation** — heuristic using Tesseract hOCR font-weight when available, wrapped in `<strong>`.
11. **Smart punctuation normalization** — straight quotes → curly quotes, `--` → em dash, `...` → ellipsis. Only in a post-pass, never destructive to list markers.
12. **Page-break hints** — insert invisible `<span epub:type="pagebreak" id="page-76"/>` anchors so readers can jump to print page numbers.
13. **Optional LLM post-OCR cleanup** (`src/llm_cleanup.py`, gated on `ANTHROPIC_API_KEY`) — sends each paragraph to Claude Haiku with a prompt like "Fix OCR errors without changing meaning or structure. Return only the corrected text." Default OFF.

### Nice-to-Have (Sprint 3+)

14. **Apple Vision OCR backend** on macOS (`--ocr-engine vision`) via pyobjc.
15. **Cover image** — first page of PDF as EPUB cover if `--cover` flag set.
16. **Per-page confidence report** written to `report.json` alongside the EPUB.

---

## Out of Scope (state explicitly in README)

- Images, figures, photographs — text only.
- Tables — will be rendered as best-effort paragraphs; no `<table>` emission.
- Footnotes / endnotes — inline text only.
- Mathematical equations.
- Multi-column layouts beyond single-column scans.
- Right-to-left scripts.
- Digital (text-layer) PDFs — those should go through a different tool like `pdftotext`.

---

## File Layout

Keep every file under ~400 lines. Organize by responsibility, not by type.

```
/Users/hugohamynen/Downloads/pdftoepub/
├── convert.py                    # CLI entry point, argparse, orchestrates pipeline (~150 lines)
├── requirements.txt              # pinned deps
├── README.md                     # install + usage, written for semi-technical user
├── src/
│   ├── __init__.py
│   ├── ocr.py                    # rasterize, preprocess, ocr_page (~250 lines)
│   ├── structure.py              # group_paragraphs, classify_blocks, detect_lists (~350 lines)
│   ├── epub_builder.py           # XHTML + EPUB assembly via ebooklib (~300 lines)
│   ├── llm_cleanup.py            # OPTIONAL Claude Haiku pass (~80 lines)
│   └── styles.css                # EPUB CSS (body, h1, h2, ol.roman, ol.alpha, .epigraph, .chapnum)
├── eval/
│   ├── run_eval.py               # end-to-end harness the evaluator runs (~200 lines)
│   ├── expected_phrases.py       # ground-truth phrase lists per sample
│   └── extract_epub_text.py      # unzip EPUB, parse XHTML, return plaintext + structure tree
├── examples/
│   ├── sample-page-76.pdf        # ALREADY EXISTS
│   └── sample-chapter-8.pdf      # ALREADY EXISTS
└── gan-harness/
    ├── spec.md                   # this file
    └── eval-rubric.md            # the evaluator's scoring rubric
```

---

## User Flow

1. User runs: `pip install -r requirements.txt`
2. User runs: `brew install tesseract poppler` (README says this explicitly).
3. User runs: `python convert.py examples/sample-page-76.pdf`
4. Terminal shows:
   ```
   [1/4] Rasterizing PDF...          1/1 pages
   [2/4] Running OCR...              1/1 pages (avg conf: 91%)
   [3/4] Detecting structure...      3 paragraphs, 1 nested list
   [4/4] Writing EPUB...
   Wrote sample-page-76.epub (1 chapter, 3 paragraphs, 1 list with 3 items + 11 sub-items)
   ```
5. User double-clicks the `.epub` — it opens in Apple Books with the paragraphs flowing correctly and the nested list properly indented.

---

## Evaluation Harness (`eval/run_eval.py`)

The evaluator runs `python eval/run_eval.py` from the repo root. The script must:

1. Run the converter on both sample PDFs:
   - `python convert.py examples/sample-page-76.pdf -o /tmp/eval-page-76.epub`
   - `python convert.py examples/sample-chapter-8.pdf -o /tmp/eval-chapter-8.epub`
   - Capture return codes, stderr, and wall-clock time.
2. For each EPUB:
   - Unzip into a temp directory (`zipfile` module).
   - Find all XHTML files in `OEBPS/` or equivalent.
   - Parse each XHTML with `xml.etree.ElementTree` or `lxml`.
   - Extract: (a) plaintext, (b) a structure tree of `h1/h2/p/ol/li` with nesting.
3. Score against `eval/expected_phrases.py`:
   - **Phrase presence**: for each expected phrase, check if it appears in the plaintext (normalized: lowercased, whitespace-collapsed, punctuation-tolerant). Use `difflib.SequenceMatcher.ratio() >= 0.85` as a fuzzy match threshold.
   - **Structure check**: verify the expected XHTML shapes (see below).
4. Run `epubcheck` if available (`which epubcheck`); if not, do best-effort zip + OPF validation.
5. Print a **machine-readable JSON block** on stdout bracketed by `===EVAL_RESULT_START===` and `===EVAL_RESULT_END===` containing:
   ```json
   {
     "text_fidelity": {"score": 0-10, "phrases_found": N, "phrases_expected": M, "details": [...]},
     "structural_formatting": {"score": 0-10, "checks": {...}},
     "epub_validity": {"score": 0-10, "epubcheck_errors": N, "opens": true/false},
     "usability": {"score": 0-10, "notes": [...]},
     "weighted_total": 0.0-10.0,
     "pass": true/false,
     "issues": [...],
     "fix_suggestions": [...]
   }
   ```

---

## Ground Truth Snippets

### `sample-page-76.pdf` expected phrases (and structure)

**Body text** (expect in plaintext, fuzzy match allowed):
- `"piece of equipment it really was"`
- `"no common or garden, or even garden-centre, wheelbarrow"`
- `"navvy barrow"`
- `"the gentlemen of that profession"`
- `"dog's bollocks"`
- `"Well, it was riddled with faults:"`
- `"It seemed to me, in short, a remarkably primitive derivation"`
- `"thousands of years since its first"`

**List structure** — expect an `<ol>` with three top-level items corresponding to roman numerals i, ii, iii. Items i) and iii) must each contain a nested `<ol>` of lettered sub-items.

Top-level roman items (fuzzy match):
- i: `"It had a wheel that was"`
- ii: `"It had thin, tubular legs that sank again in soft ground, ruined lawns, and caused the thing to fall over"`
- iii: `"It had a folded steel body with four faults of its own"`

Sub-items under i) (5 expected):
- a: `"Generally badly shaped"` or `"unstable when carrying heavy loads"`
- b: `"prone to punctures"`
- c: `"inclined to sink in soft ground"` or `"much the mud usually found in environments where it is used"`
- d: `"likely to dig ruts in your lawn"`
- e: `"didn't fit properly"`

Sub-items under iii) (4 expected):
- a: `"sharp edges that bashed your legs and smashed whoever opened the wooden door jambs"`
- b: `"when you filled it with cement it dribbled out through the cracks"`
- c: `"cement sent it in stuck to the steel sides"` (OCR likely imperfect — fuzzy threshold 0.7 for this one)
- d: `"an open shape so that when you filled it with cement it slopped out over the sides as you wheeled"`

**Scoring note**: the sub-item OCR will be imperfect because those cells are narrow. Use fuzzy threshold 0.75 for sub-items and 0.85 for body text and top-level items.

### `sample-chapter-8.pdf` expected phrases (and structure)

- Chapter number: `"8"` present at top of first XHTML file (either as its own heading-tagged element or styled opener).
- Chapter title as `<h1>` or `<h2>`: `"In the land of the blind"` (ellipsis optional in match).
- Italic epigraph paragraph: `"Thank you, no"` AND `"quite happy in the gardening market"` AND `"Jeremy Fry"` AND `"vegetable garden"` — and the XHTML element containing this text must have either an `<em>` wrapper, `class="epigraph"`, or `font-style: italic` in its inline style.
- Body opener: `"After this amazing weekend I could hardly wait to get back to the office in Corsham"`
- `"horrible though it was"`
- `"unusual feeling for me"`
- `"growing tired of life at Kirk-Dyson"`
- `"terminating my relationship with the company"`
- `"six months before"`
- `"Boards of directors are predictable like that"`

**Structural checks**:
- Exactly one `<h1>` or `<h2>` in the XHTML covering "In the land of the blind".
- The epigraph paragraph appears BEFORE the body paragraphs in document order.
- At least 3 distinct `<p>` elements for body text (so the scan wasn't collapsed into one giant paragraph).

---

## Install & Run Instructions (README content, semi-technical)

```markdown
# Parchment

Turn scanned book PDFs into clean EPUB files you can read on your phone.

## What you need first (one-time setup)

1. Python 3.9 or newer. On macOS you probably already have it:
   python3 --version

2. Two system tools. Install with Homebrew:
   brew install tesseract poppler

   - `tesseract` is the OCR engine (reads text from images).
   - `poppler` lets Python turn PDF pages into images.

3. The Python packages this project needs:
   pip install -r requirements.txt

## How to use it

Convert one PDF:
   python convert.py path/to/book.pdf

Choose the output name:
   python convert.py path/to/book.pdf -o my-book.epub

Try it on the sample files included in this repo:
   python convert.py examples/sample-page-76.pdf
   python convert.py examples/sample-chapter-8.pdf

You'll see a short progress log, then an `.epub` file in the current folder.
Double-click it to open in Apple Books, or import into Calibre.

## If something goes wrong

- `tesseract: command not found` → run `brew install tesseract`
- `Unable to get page count. Is poppler installed?` → run `brew install poppler`
- Output text looks garbled → try a higher DPI: `--dpi 400`
- Output has no chapter titles → the scan's font sizes may be too uniform;
  you can force a heading with a page-range flag (coming soon).

## Optional: LLM cleanup pass

If you have an Anthropic API key, you can enable a post-OCR cleanup that
fixes common OCR mistakes without changing meaning:
   export ANTHROPIC_API_KEY=sk-ant-...
   python convert.py book.pdf --llm-cleanup
This is off by default and costs a few cents per book.
```

---

## Evaluation Criteria (summary — full rubric in `eval-rubric.md`)

| Dimension | Weight |
|---|---|
| Text Fidelity (OCR accuracy on sample PDFs) | 0.45 |
| Structural Formatting (paragraphs, headings, nested lists) | 0.30 |
| EPUB Validity & Opens (valid EPUB 3, TOC, renders) | 0.15 |
| Usability / Setup (README, install flow, errors) | 0.10 |

**Pass threshold**: weighted total ≥ 8.0.

---

## Sprint Plan

### Sprint 1 — "Text comes out"
- Goals: raw OCR pipeline working end-to-end on both sample PDFs; EPUB that opens.
- Features: #1 (rasterize), #2 (preprocess), #3 (OCR), #8 (EPUB assembly — minimal), #9 (CLI).
- Definition of done: `python convert.py examples/sample-page-76.pdf` produces an EPUB that opens in Apple Books and contains at least 80% of the expected phrases as one big blob of text. No structure yet.

### Sprint 2 — "Paragraphs and headings"
- Goals: paragraph reconstruction and heading detection working.
- Features: #4 (paragraphs), #5 (headings), #6 (italic/epigraph heuristic).
- Definition of done: chapter-8 sample shows "8" as chapter number, "In the land of the blind…" as `<h1>`, the epigraph as italic, and the body as separate paragraphs.

### Sprint 3 — "Nested lists"
- Goals: the hardest structural problem — roman/lettered nested lists on page 76.
- Features: #7 (detect_lists with indent + regex).
- Definition of done: page 76 EPUB renders the i/ii/iii list with (a)/(b)/(c) children correctly nested and visually indented.

### Sprint 4 — "Polish and eval"
- Goals: eval harness, README polish, error messages, stretch items.
- Features: `eval/run_eval.py`, #11 (smart punctuation), #13 (LLM cleanup, optional).
- Definition of done: `python eval/run_eval.py` prints a JSON result block; weighted total ≥ 8.0 on both samples; README passes the "could my mum follow this?" test.
