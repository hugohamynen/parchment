// Pipeline orchestrator.
//
// Exposes a single async function `convert()` that takes a File (or Blob)
// and a set of progress callbacks. Steps:
//   1. Rasterize each PDF page to a canvas.
//   2. Run Tesseract.js OCR on each canvas, collect word-level layout.
//   3. Run the JS port of the Python structure heuristics.
//   4. Build and return an EPUB 3 blob.

import { loadPdf, needsOcr } from "./pdf-rasterize.js";
import { createOcrWorker } from "./ocr.js";
import { buildChapters, summarize } from "./structure.js";
import { buildEpub } from "./epub.js";

const TEXT_LAYER_HINT =
  "This looks like a digital PDF with a real text layer. OCR is unnecessary and will be slower and less accurate than a tool that reads the existing text (for example `pdftotext`).";

/**
 * @param {File|Blob} file
 * @param {{
 *   onStage: (stage: "rasterize"|"ocr"|"structure"|"epub", info: any) => void,
 *   onThumbnail?: (i: number, dataUrl: string) => void,
 *   sourceName?: string,
 * }} callbacks
 */
export async function convert(file, callbacks = {}) {
  const { onStage = () => {}, onThumbnail, sourceName = file.name || "document.pdf" } = callbacks;

  // ----- Stage 1: rasterize -----
  onStage("rasterize", { status: "starting", progress: 0 });

  // A quick text-layer probe. Not a hard error; we surface it as a warning.
  let textLayerWarning = null;
  try {
    const shouldOcr = await needsOcr(file);
    if (!shouldOcr) textLayerWarning = TEXT_LAYER_HINT;
  } catch (_) { /* ignore; carry on */ }

  const pdf = await loadPdf(file);
  const numPages = pdf.numPages;
  const pageCanvases = [];
  for (let i = 0; i < numPages; i++) {
    const canvas = await pdf.renderPage(i);
    pageCanvases.push(canvas);
    if (onThumbnail) {
      try { onThumbnail(i, pdf.thumbnail(canvas)); } catch (_) { /* ignore */ }
    }
    onStage("rasterize", {
      status: "rendering",
      progress: (i + 1) / numPages,
      current: i + 1,
      total: numPages,
    });
  }
  await pdf.close();
  onStage("rasterize", { status: "done", progress: 1, current: numPages, total: numPages });

  // ----- Stage 2: OCR -----
  onStage("ocr", { status: "starting", progress: 0, current: 0, total: numPages });

  const worker = await createOcrWorker({
    onProgress: (p) => {
      // `status` messages include things like "loading language traineddata",
      // "initializing tesseract", "recognizing text". We only forward loading
      // progress; page-by-page recognition progress is emitted per-page below.
      if (p.status && p.status.indexOf("recognizing") === -1) {
        onStage("ocr", { status: p.status, progress: 0, current: 0, total: numPages });
      }
    },
  });

  const ocrPages = [];
  let confSum = 0;
  let confN = 0;
  try {
    for (let i = 0; i < numPages; i++) {
      const canvas = pageCanvases[i];
      const { words, meanConf } = await worker.recognize(canvas);
      ocrPages.push({
        pageIndex: i,
        width: canvas.width,
        height: canvas.height,
        words,
        meanConf,
      });
      if (Number.isFinite(meanConf) && meanConf > 0) {
        confSum += meanConf;
        confN += 1;
      }
      onStage("ocr", {
        status: "recognizing",
        progress: (i + 1) / numPages,
        current: i + 1,
        total: numPages,
      });
    }
  } finally {
    await worker.terminate();
  }
  const avgConf = confN ? confSum / confN : 0;
  onStage("ocr", { status: "done", progress: 1, current: numPages, total: numPages, avgConf });

  // ----- Stage 3: structure -----
  onStage("structure", { status: "starting", progress: 0 });
  const baseName = stripExt(sourceName);
  const chapters = buildChapters(ocrPages, baseName, sourceName);
  const stats = summarize(chapters);
  onStage("structure", { status: "done", progress: 1, ...stats });

  // ----- Stage 4: EPUB -----
  onStage("epub", { status: "starting", progress: 0 });
  const blob = await buildEpub(chapters, { title: baseName });
  onStage("epub", { status: "done", progress: 1, bytes: blob.size });

  return {
    blob,
    filename: `${baseName}.epub`,
    stats: { ...stats, avgConf, pages: numPages, textLayerWarning },
  };
}

function stripExt(name) {
  return name.replace(/\.[^.]+$/, "");
}
