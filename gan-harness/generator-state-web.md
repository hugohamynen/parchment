# Generator State (Web UI) — Iteration 001

## What Was Built

A **100% client-side** browser app in `web/` that converts scanned PDFs to
EPUB entirely inside the user's tab. No backend, no upload. It deploys to
GitHub Pages by serving the `web/` directory as the site root.

### File tree

```
web/
├── index.html              (166 lines)  drag-drop UI, three stages + error
├── sw.js                   ( 39 lines)  optional SW for CDN caching (not registered by default)
├── css/
│   ├── style.css           (147 lines)  page shell, imports tokens + components
│   ├── tokens.css          ( 41 lines)  palette, typography, rhythm, motion
│   └── components.css      (242 lines)  stage / dropzone / steps / stats / error
├── js/
│   ├── main.js             (343 lines)  UI state machine, dropzone, progress, stats
│   ├── pipeline.js         (124 lines)  orchestrator (rasterize → OCR → structure → EPUB)
│   ├── pdf-rasterize.js    ( 92 lines)  PDF.js 4.10.38 wrapper + text-layer probe
│   ├── ocr.js              (185 lines)  Tesseract.js 5.1.1 wrapper; Python-shaped word records
│   ├── lines.js            (121 lines)  port of src/lines.py
│   ├── lists.js            (138 lines)  port of src/lists.py (nested-list detection)
│   ├── structure.js        (217 lines)  port of src/structure.py
│   ├── epub.js             (195 lines)  EPUB 3 zip builder via JSZip 3.10.1
│   └── styles-data.js      ( 83 lines)  src/styles.css embedded as a JS string
└── examples/
    └── sample-alice-combined.pdf       copied from repo root for GH Pages
```

All files are well under the 400-line cap. No emoji. No frameworks.

## External libraries (pinned)

- **pdfjs-dist@4.10.38** — ES module import from jsDelivr. Worker URL also pinned.
- **tesseract.js@5.1.1** — UMD bundle loaded via `<script src>`; accessed as
  `window.Tesseract`. Uses `createWorker('eng', 1, { logger })` so the UI can
  forward progress.
- **jszip@3.10.1** — UMD bundle; accessed as `window.JSZip` inside `epub.js`.

All three URLs were verified with `curl` before wiring them up.

## Port of the Python heuristics

`js/lines.js + js/lists.js + js/structure.js` mirror the three Python files
with the same thresholds verbatim:

- **Line grouping** with (block, par, line) keys; running-header / footer
  stripping at 10%/90% of page height; mixed-line splitter for roman+alpha
  fused by OCR.
- **Lists**: roman parents `/^\(?[ivxl]{1,6}[\).]\s/`, alpha children
  `/^\([a-z]\)\s/`; x-coordinate binning into outer/inner; wrap continuation
  join ("equip-\nment" → "equipment" only when the continuation is lowercase).
- **Structure**: median body-height → `h1 ≥ 1.8×`, `h2 ≥ 1.45×`; paragraph
  break on `gap > median × 1.4` or indent + terminal punctuation; epigraph
  detection (short paragraph right after a heading).
- **Sub-item ordering fix (explicit)**: after grouping, each parent's
  `children` array is sorted by marker letter. A prominent comment calls out
  the Python bug this works around.

## EPUB 3 output

Zip layout matches the Python output:

```
mimetype                           STORED, first entry, uncompressed
META-INF/container.xml
OEBPS/content.opf                  UUID identifier, title, en, manifest, spine
OEBPS/nav.xhtml                    <nav epub:type="toc">
OEBPS/style/styles.css             verbatim copy of src/styles.css
OEBPS/chap_NNN.xhtml
```

Class names (`.chapnum`, `.epigraph`, `ol.roman`, `ol.alpha`) are identical
so both pipelines render the same way in a reader.

## UI

Swiss / utilitarian per the spec:
- Paper background `#faf7f1`, ink `#1b1b1b`, muted gray, steel-blue accent,
  dark-red error.
- System serif body (`Iowan Old Style`, `Palatino`, Georgia), Inter sans for
  headings and UI chrome.
- Single-column layout, max-width 680px, thin-dashed drop zone (no icons, no
  emoji), hover darkens to `#f3efe5`.
- Four-step progress panel with a fill meter per step + page counter, live
  region via `aria-live="polite"`.
- First-run banner: "First run downloads ~15 MB of OCR data…", dismissed
  after first successful conversion (localStorage).
- Error box with filename + message + targeted hint (digital PDF hint,
  OCR-data hint, encrypted-PDF hint, corrupt-PDF hint).
- Dropzone is a keyboard-activated button with visible `:focus-visible` ring,
  `role="button"`, `tabindex="0"`, and a labelled hidden file input.

## Verification done in sandbox

1. `node --check` passes on every JS file (ES module syntax OK).
2. Static server serves every file with HTTP 200:
   - index.html, css/\*.css, js/\*.js, sw.js, examples/sample-alice-combined.pdf.
3. A Node smoke test (`/tmp/parchment-smoke.mjs`) fed synthetic OCR word data
   through `linesFromPage → detectLists → buildChapters → summarize` and the
   sub-item sort-fix was exercised: children came in as (b),(a) and were
   rendered as a,b.
4. A second Node smoke test (`/tmp/epub-smoke.mjs`) built a real EPUB blob
   with JSZip and verified:
   - Zip signature `504b0304` on byte 0.
   - First entry filename is `mimetype`.
   - First entry compression method is `0` (STORE).
   - `OEBPS/content.opf`, `OEBPS/nav.xhtml`, `OEBPS/chap_001.xhtml`, and
     `OEBPS/style/styles.css` are all present.
   - OPF has a UUID identifier, title, language, manifest, spine.
   - Chapter XHTML renders `.chapnum`, `<h1>`, `.epigraph`, and nested
     `<ol class="roman">` / `<ol class="alpha">` correctly.
5. `python3 -m http.server 8080` from inside `web/` serves everything with
   200s — confirms GH Pages compatibility (only relative paths).

## What was NOT verified

- **End-to-end browser run with Tesseract.js** was not executed. The
  Playwright MCP tools named in the spec are not available in this shell
  (only the `computer-use` MCP is wired, and it only works with browsers
  that are already running). Per the spec's escape hatch, OCR functionality
  is wired but could not be exercised with the live language-data download.
  Code review against the Tesseract.js 5.x docs (block → paragraph → line →
  word hierarchy, `createWorker` signature, `setParameters` for PSM) should
  catch any drift. Both the structure port and the EPUB builder **were**
  exercised on synthetic data in Node.

## Known issues / tradeoffs

- `raster scale = 2.2` (roughly 160 DPI) was chosen as a middle ground.
  The Python CLI uses 300 DPI; in the browser 300 DPI quickly exhausts the
  canvas size limit on large books. Accuracy will be slightly lower than
  Python on tight-tracked pages.
- JSZip emits empty directory entries (`META-INF/`, `OEBPS/`, `OEBPS/style/`)
  in the zip. EPUB 3 readers ignore them; `epubcheck` will emit warnings,
  not errors. Removing them would require a lower-level zip writer.
- Service worker `sw.js` is present but NOT registered; turn on in `main.js`
  with `navigator.serviceWorker.register('sw.js')` when desired.
- No build step; the whole site is static vanilla JS + CSS. No bundler.

## Dev server

- URL: `http://localhost:8080` when running `python3 -m http.server 8080`
  from inside `/Users/hugohamynen/Downloads/pdftoepub/web`.
- Command: `python3 -m http.server 8080` (any static server works).
- Deploy path: set GitHub Pages to serve the `web/` directory.
