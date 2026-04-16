# Evaluation Rubric: Parchment (Scanned-PDF-to-EPUB)

> Evaluator mode: **code-only**. No browsers, no Playwright, no dev server.
> Runner: `python eval/run_eval.py` from the repo root (`/Users/hugohamynen/Downloads/pdftoepub`).
> Expected runtime: < 90 seconds on both sample PDFs combined.

---

## How to score

1. Run the eval script. It will produce a JSON block on stdout between `===EVAL_RESULT_START===` and `===EVAL_RESULT_END===` with raw numbers (phrase hits, structural matches, validity checks).
2. For each dimension below, assign a 0–10 score using the anchors.
3. Compute the weighted total.
4. Compare to the pass threshold.
5. Emit the final result in the structured format at the bottom of this file.

If the eval script fails to run at all, **all dimensions collapse to 0** except Usability, which is capped at 3.

---

## Dimension 1 — Text Fidelity (weight: 0.45)

**What it measures**: Does the OCR correctly read the words on the page? This is the user's stated #1 priority.

**How it's computed**: `eval/run_eval.py` performs fuzzy phrase matching on the extracted EPUB plaintext against `eval/expected_phrases.py`. Body-text and top-level list phrases use a SequenceMatcher ratio threshold of 0.85; narrow-cell sub-list items use 0.75. Total of ~25 expected phrases across both samples.

**Scoring anchors**:

| Score | What this looks like |
|---|---|
| **0** | Eval script does not run, OR no EPUB produced, OR EPUB contains no recognizable text from the samples. |
| **3** | 30–45% of expected phrases present. Heavy OCR garbling (e.g., `rn` → `m`, lost words, jumbled word order within lines). |
| **6** | 60–75% of phrases present. Body paragraphs mostly readable, but list sub-items are noisy and 2–3 body phrases are missing or mangled. |
| **9** | 90%+ of phrases present, including most sub-list items. OCR noise limited to occasional character swaps that don't affect comprehension. |
| **10** | All expected phrases present (≥95%) with ≤1 character error per 50 characters. Sub-list items recovered even in narrow cells. |

**Fix suggestions the evaluator should offer**:
- If score < 6: check DPI (should be ≥ 300), check that preprocessing deskews and normalizes background, try `--psm 6` or `--psm 4` Tesseract page segmentation mode.
- If sub-items are missing: the narrow right-column cells on page 76 may need per-region OCR with tighter bounding-box preprocessing.

---

## Dimension 2 — Structural Formatting (weight: 0.30)

**What it measures**: Does the EPUB XHTML reflect the semantic structure of the source — paragraphs joined correctly, chapter titles as headings, nested lists actually nested?

**How it's computed**: `eval/run_eval.py` parses each XHTML file and runs six structural checks. Each check is worth a fixed share of the dimension:

| Check | Weight within dimension |
|---|---|
| A. Paragraph joining on page 76 (body is 2–5 `<p>` elements, not per-line fragments) | 0.15 |
| B. Chapter title "In the land of the blind" is an `<h1>` or `<h2>` | 0.15 |
| C. Chapter number "8" is present as distinct heading-tier element (not merged into body) | 0.10 |
| D. Epigraph on chapter-8 page is wrapped in `<em>` or has class `epigraph` / italic style | 0.15 |
| E. Page-76 nested list: top-level `<ol>` exists with ≥ 3 `<li>` items | 0.20 |
| F. Page-76 nested list: items i) and iii) each contain a nested `<ol>` with ≥ 3 lettered `<li>` children | 0.25 |

Structural dimension score = (sum of achieved weights) × 10.

**Scoring anchors**:

| Score | What this looks like |
|---|---|
| **0** | No `<p>`, `<h1>`, or `<ol>` elements in the EPUB. Text dumped as a single blob. |
| **3** | Paragraphs exist but are fragmented per-line. No heading detection. Lists rendered as flat paragraphs with marker text inlined. |
| **6** | Paragraphs mostly joined. Chapter title detected as heading. Lists exist as `<ol>` but not nested — children are flat siblings of parents. |
| **9** | Paragraphs joined correctly. Heading, chapter number, and epigraph all distinguished. Nested list present with correct parent-child hierarchy but one or two sub-items in the wrong branch. |
| **10** | All six structural checks pass. List nesting is exact: i/ii/iii parents, (a)–(e) children under i, (a)–(d) children under iii, in document order. |

**Fix suggestions**:
- If paragraphs fragment: lower the vertical-gap-ratio threshold for paragraph break detection (try 1.3 instead of 1.4); also verify hyphenation join logic.
- If nested list is flat: ensure the list detector is using `left` x-coordinate bins, not just regex. Children should have a larger `left` value than parents by a clear margin.
- If chapter title is missed: check the font-size ratio — chapter-8's title is ~1.5× body height; threshold may need to be 1.4× instead of 1.6×.

---

## Dimension 3 — EPUB Validity & Opens (weight: 0.15)

**What it measures**: Is the output a real, valid EPUB 3 that a reader can actually open?

**How it's computed**:
- **Zip sanity** (worth 0.2): file is a valid ZIP and contains `mimetype`, `META-INF/container.xml`, `*.opf`.
- **OPF metadata** (worth 0.2): valid `<metadata>` with title, language, identifier.
- **TOC presence** (worth 0.2): `nav.xhtml` (EPUB 3) or `toc.ncx` exists and lists at least one entry.
- **XHTML well-formedness** (worth 0.2): every XHTML file parses without errors.
- **epubcheck pass** (worth 0.2): if `epubcheck` is on PATH, zero errors; warnings OK. If not installed, this sub-check is scored `0.1` (half credit) when the other four pass.

Dimension score = (achieved sub-weights) × 10.

**Scoring anchors**:

| Score | What this looks like |
|---|---|
| **0** | No file produced, or file is not a valid ZIP. |
| **3** | ZIP is valid but missing required EPUB components (no OPF or no container.xml). Won't open in any reader. |
| **6** | Opens in lenient readers (Calibre) but has epubcheck errors or missing TOC. |
| **9** | Valid EPUB 3, opens in Apple Books, TOC works, epubcheck emits only warnings. |
| **10** | Valid EPUB 3, epubcheck 0 errors 0 warnings, TOC clickable, reflows correctly. |

**Fix suggestions**:
- Use `ebooklib.epub.write_epub(path, book, {})` — the empty options dict prevents duplicated mimetype issues.
- Ensure every XHTML file is added via `book.add_item(...)` AND referenced in `book.spine` AND included in `book.toc`.
- Always add the `nav` item: `book.add_item(epub.EpubNav())`.

---

## Dimension 4 — Usability / Setup (weight: 0.10)

**What it measures**: Can a semi-technical user clone this repo and run it without reading code?

**How it's computed**: manual review by the evaluator against a checklist (eval script can only report presence/absence of files):

| Check | Weight within dimension |
|---|---|
| `README.md` exists and explains install in plain English | 0.2 |
| `requirements.txt` exists, installs cleanly with `pip install -r requirements.txt` in a fresh venv | 0.2 |
| README mentions `brew install tesseract poppler` explicitly | 0.15 |
| `python convert.py --help` prints usable help text | 0.15 |
| Missing-dependency errors are actionable (mention the `brew install` command) | 0.15 |
| README documents the optional `ANTHROPIC_API_KEY` LLM cleanup flag | 0.15 |

Dimension score = (achieved sub-weights) × 10.

**Scoring anchors**:

| Score | What this looks like |
|---|---|
| **0** | No README or README is a generated placeholder. |
| **3** | README exists but assumes deep Python knowledge; no mention of system deps; errors show raw stack traces. |
| **6** | README covers install and basic usage; errors are clear but help text is terse. |
| **9** | README is written for a semi-technical user, covers install, usage, troubleshooting, and optional features. |
| **10** | README is genuinely friendly, errors always suggest a fix command, `--help` output is a joy to read. |

**Fix suggestions**:
- Wrap every `subprocess.run(['tesseract', ...])` call in a `FileNotFoundError` handler that prints `"Tesseract not found. Install with: brew install tesseract"` and exits 1.
- Pin versions in `requirements.txt` (`pdf2image==1.17.0` etc.) so installs don't drift.

---

## Weighted total & pass threshold

```
weighted_total =
  0.45 × text_fidelity +
  0.30 × structural_formatting +
  0.15 × epub_validity +
  0.10 × usability
```

**Pass**: `weighted_total ≥ 8.0`.

A run cannot pass if **Text Fidelity < 6.0** OR **Structural Formatting < 5.0**, even if the weighted total is ≥ 8.0. These are gate dimensions because the user explicitly named them as the primary success metric.

---

## Evaluator output format (the evaluator agent should emit exactly this)

```markdown
## Evaluation Result — Iteration N

**Weighted total**: X.XX / 10.0
**Pass**: yes / no
**Gate check**: text_fidelity=X.X (≥6 required), structural=X.X (≥5 required)

### Scores per dimension

| Dimension | Weight | Score | Weighted |
|---|---|---|---|
| Text Fidelity | 0.45 | X.X | X.XX |
| Structural Formatting | 0.30 | X.X | X.XX |
| EPUB Validity & Opens | 0.15 | X.X | X.XX |
| Usability / Setup | 0.10 | X.X | X.XX |

### Evidence

- Phrases found: N / M (page-76: a/b, chapter-8: c/d)
- Structural checks passed: [list which of A–F passed]
- EPUB validity: epubcheck errors=N, warnings=M
- Raw JSON from eval harness:
  ```json
  { ... paste the block between ===EVAL_RESULT_START=== and ===EVAL_RESULT_END=== ... }
  ```

### Top issues (ranked by impact)

1. [CRITICAL / HIGH / MEDIUM] — short description — which dimension it hurts
2. ...

### Concrete fix suggestions for the next iteration

1. [Specific file and function] — [what to change] — [why this should help]
2. ...

### What's working well (keep)

- ...
```

---

## Script location

The evaluator runs:
```
cd /Users/hugohamynen/Downloads/pdftoepub
python eval/run_eval.py
```

Supporting scripts may live in `scripts/` if needed (e.g., `scripts/install_check.sh` to verify system deps). The primary entry point for the evaluator is always `eval/run_eval.py`.
