// PDF rasterization: thin wrapper over PDF.js.
//
// Exposes `loadPdf(fileOrArrayBuffer)` which returns an object with:
//   - numPages: number
//   - renderPage(index, scale): Promise<HTMLCanvasElement>
//
// The Python pipeline uses 300dpi. PDF.js `scale` is "1.0 = 72 DPI" so a
// scale of about 2.2 gives a good OCR-ready raster (~160 DPI) which is a
// reasonable browser compromise — 300 DPI blows up memory for large pages.

import * as pdfjsLib from "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.mjs";

pdfjsLib.GlobalWorkerOptions.workerSrc =
  "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.worker.mjs";

/** Default raster scale (tuned for OCR accuracy vs. RAM). */
export const DEFAULT_SCALE = 2.2;

/**
 * Load a PDF from a File, Blob, or ArrayBuffer.
 * Returns an object with the page count and a render function.
 */
export async function loadPdf(source) {
  const data = await toArrayBuffer(source);
  const doc = await pdfjsLib.getDocument({ data }).promise;

  return {
    numPages: doc.numPages,
    async renderPage(index, scale = DEFAULT_SCALE) {
      const page = await doc.getPage(index + 1);
      const viewport = page.getViewport({ scale });
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      const ctx = canvas.getContext("2d", { willReadFrequently: false });
      // Paint white first so transparent PDF backgrounds don't confuse OCR.
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      await page.render({ canvasContext: ctx, viewport }).promise;
      page.cleanup();
      return canvas;
    },
    async close() {
      try { await doc.cleanup(); } catch (_) { /* ignore */ }
      try { await doc.destroy(); } catch (_) { /* ignore */ }
    },
    /** Pull out a small JPEG thumbnail of a canvas for the progress UI. */
    thumbnail(canvas, maxW = 96) {
      const ratio = canvas.height / canvas.width;
      const w = Math.min(maxW, canvas.width);
      const h = Math.round(w * ratio);
      const tc = document.createElement("canvas");
      tc.width = w;
      tc.height = h;
      tc.getContext("2d").drawImage(canvas, 0, 0, w, h);
      return tc.toDataURL("image/jpeg", 0.6);
    },
  };
}

async function toArrayBuffer(src) {
  if (src instanceof ArrayBuffer) return src;
  if (src && typeof src.arrayBuffer === "function") {
    return await src.arrayBuffer();
  }
  throw new Error("Unsupported PDF source (expected File, Blob or ArrayBuffer)");
}

/**
 * Heuristic text-layer check. If the first couple of pages have a non-trivial
 * text layer, the PDF is almost certainly digital-born and OCR is overkill —
 * we surface this to the user so they can reach for pdftotext instead.
 *
 * Returns true when we think OCR is necessary, false when a text layer exists.
 */
export async function needsOcr(source) {
  const data = await toArrayBuffer(source);
  const doc = await pdfjsLib.getDocument({ data }).promise;
  try {
    const pagesToProbe = Math.min(doc.numPages, 2);
    let totalChars = 0;
    for (let i = 1; i <= pagesToProbe; i++) {
      const page = await doc.getPage(i);
      const content = await page.getTextContent();
      for (const item of content.items) totalChars += (item.str || "").length;
      page.cleanup();
    }
    return totalChars < 40; // essentially empty text layer
  } finally {
    try { await doc.destroy(); } catch (_) { /* ignore */ }
  }
}
