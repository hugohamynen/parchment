// Tesseract.js wrapper.
//
// Tesseract.js 5.x ships a UMD bundle that attaches to `window.Tesseract`.
// We wrap it in an ES module so the rest of the pipeline can `import` it.
//
// The goal of this module is to emit "Word" records shaped like the Python
// pipeline's: {text, left, top, width, height, conf, block_num, par_num,
// line_num, word_num}. The rest of structure.js can then be a straight port.

const MIN_WORD_CONF = 30;

function getTesseract() {
  if (typeof window === "undefined" || !window.Tesseract) {
    throw new Error(
      "Tesseract.js did not load. Check your network connection and try again."
    );
  }
  return window.Tesseract;
}

/**
 * Build a reusable Tesseract worker. Progress callbacks fire while the worker
 * downloads its WASM and language data (first run) and while it recognizes.
 *
 * The returned object exposes { recognize, terminate }.
 */
export async function createOcrWorker({ onProgress } = {}) {
  const Tesseract = getTesseract();
  const worker = await Tesseract.createWorker("eng", 1, {
    logger: (msg) => {
      if (!onProgress) return;
      // msg = { status, progress, userJobId, ... }
      onProgress({
        status: msg.status || "",
        progress: typeof msg.progress === "number" ? msg.progress : 0,
      });
    },
  });

  // PSM 4 == single column of text of variable sizes; matches the Python
  // pipeline default. See tesseract/src/api/apitypes.h.
  await worker.setParameters({ tessedit_pageseg_mode: "4" });

  return {
    /** Returns { words, meanConf } for the given HTMLCanvasElement/image. */
    async recognize(source) {
      const { data } = await worker.recognize(source, {}, { words: true });
      return toWordList(data);
    },
    async terminate() {
      try { await worker.terminate(); } catch (_) { /* ignore */ }
    },
  };
}

/** Convert Tesseract.js `data` into Python-shaped Word[] plus confidence. */
export function toWordList(data) {
  const words = [];
  const confs = [];
  let blockNum = 0;
  let parNum = 0;
  let lineNum = 0;

  const blocks = data.blocks || [];
  if (blocks.length > 0) {
    // Walk the block → paragraph → line → word tree that tesseract.js exposes.
    for (let bi = 0; bi < blocks.length; bi++) {
      blockNum = bi + 1;
      const block = blocks[bi];
      const paragraphs = block.paragraphs || [];
      for (let pi = 0; pi < paragraphs.length; pi++) {
        parNum = pi + 1;
        const para = paragraphs[pi];
        const lines = para.lines || [];
        for (let li = 0; li < lines.length; li++) {
          lineNum = li + 1;
          const ln = lines[li];
          const lineWords = ln.words || [];
          lineWords.forEach((w, wi) => {
            const word = makeWord(w, {
              block_num: blockNum,
              par_num: parNum,
              line_num: lineNum,
              word_num: wi + 1,
            });
            if (word) {
              words.push(word);
              if (word.conf >= 0) confs.push(word.conf);
            }
          });
        }
      }
    }
  } else if (Array.isArray(data.words)) {
    // Fallback path if the hierarchy isn't present.
    let prevLine = -1;
    let wn = 0;
    data.words.forEach((w, idx) => {
      // Group by `w.line` when available, else treat each word as its own line.
      const ln = typeof w.line === "number" ? w.line : idx;
      if (ln !== prevLine) {
        lineNum += 1;
        prevLine = ln;
        wn = 0;
      }
      wn += 1;
      const word = makeWord(w, {
        block_num: 1,
        par_num: 1,
        line_num: lineNum,
        word_num: wn,
      });
      if (word) {
        words.push(word);
        if (word.conf >= 0) confs.push(word.conf);
      }
    });
  }

  const meanConf = confs.length
    ? confs.reduce((a, b) => a + b, 0) / confs.length
    : 0;

  return {
    words: filterLowConfidence(words),
    meanConf,
  };
}

function makeWord(raw, coords) {
  const text = (raw.text || "").trim();
  if (!text) return null;
  const bbox = raw.bbox || {};
  const x0 = num(bbox.x0);
  const y0 = num(bbox.y0);
  const x1 = num(bbox.x1);
  const y1 = num(bbox.y1);
  return {
    text,
    left: x0,
    top: y0,
    width: Math.max(0, x1 - x0),
    height: Math.max(0, y1 - y0),
    conf: typeof raw.confidence === "number" ? raw.confidence : -1,
    block_num: coords.block_num,
    par_num: coords.par_num,
    line_num: coords.line_num,
    word_num: coords.word_num,
  };
}

function num(v) { return Number.isFinite(v) ? Math.round(v) : 0; }

/** Same rule as Python: keep high-conf words; allow low-conf words sandwiched
 *  between two high-conf neighbours on the same line (OCR often underrates
 *  short function words like "of", "to"). */
export function filterLowConfidence(words) {
  const byLine = new Map();
  for (const w of words) {
    const k = `${w.block_num}|${w.par_num}|${w.line_num}`;
    if (!byLine.has(k)) byLine.set(k, []);
    byLine.get(k).push(w);
  }
  const kept = [];
  for (const line of byLine.values()) {
    line.sort((a, b) => a.left - b.left);
    for (let i = 0; i < line.length; i++) {
      const w = line[i];
      if (w.conf >= MIN_WORD_CONF) {
        kept.push(w);
        continue;
      }
      const prevOk = i > 0 && line[i - 1].conf >= MIN_WORD_CONF;
      const nextOk = i < line.length - 1 && line[i + 1].conf >= MIN_WORD_CONF;
      if (prevOk && nextOk && w.text.length >= 1) kept.push(w);
    }
  }
  kept.sort((a, b) => {
    if (a.block_num !== b.block_num) return a.block_num - b.block_num;
    if (a.par_num !== b.par_num) return a.par_num - b.par_num;
    if (a.line_num !== b.line_num) return a.line_num - b.line_num;
    return a.word_num - b.word_num;
  });
  return kept;
}
