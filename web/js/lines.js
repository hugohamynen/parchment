// Line-level OCR primitives: JS port of src/lines.py.
//
// Groups OCR words into reading-order lines, strips running headers /
// footers near the page margins, and handles the "mixed line" case where
// Tesseract fuses two adjacent list markers onto one OCR line.

export function median(nums) {
  if (!nums.length) return 0;
  const s = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

export function mean(nums) {
  return nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : 0;
}

function lineBounds(words) {
  let l = Infinity, r = -Infinity, t = Infinity, b = -Infinity;
  for (const w of words) {
    if (w.left < l) l = w.left;
    if (w.left + w.width > r) r = w.left + w.width;
    if (w.top < t) t = w.top;
    if (w.top + w.height > b) b = w.top + w.height;
  }
  return { left: l, right: r, top: t, bottom: b };
}

function makeLine(blockNum, parNum, lineNum, words, pageIndex) {
  const bb = lineBounds(words);
  const heights = words.map((w) => w.height);
  return {
    block_num: blockNum,
    par_num: parNum,
    line_num: lineNum,
    words,
    page_index: pageIndex,
    left: bb.left,
    right: bb.right,
    top: bb.top,
    bottom: bb.bottom,
    median_height: median(heights),
    get text() { return words.map((w) => w.text).join(" "); },
  };
}

/** A roman marker followed, after a large horizontal gap, by an (a)-style
 *  marker — two columns fused onto one OCR line. Returns the split index. */
function findMixedSplit(words) {
  if (words.length < 3) return null;
  if (!/^\(?[ivxlIVXL]{1,6}[\).]?$/.test(words[0].text)) return null;
  for (let i = 1; i < words.length; i++) {
    if (/^\([a-zA-Z]\)$/.test(words[i].text)) {
      const gap = words[i].left - (words[i - 1].left + words[i - 1].width);
      if (gap > words[i].height * 2) return i;
    }
  }
  return null;
}

export function linesFromPage(page) {
  const groups = new Map();
  for (const w of page.words) {
    const key = `${w.block_num}|${w.par_num}|${w.line_num}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(w);
  }

  const out = [];
  for (const [key, words] of groups.entries()) {
    words.sort((a, b) => a.left - b.left);
    const [blockNum, parNum, lineNum] = key.split("|").map((n) => parseInt(n, 10));
    const splitIdx = findMixedSplit(words);
    if (splitIdx != null) {
      const left = words.slice(0, splitIdx);
      const right = words.slice(splitIdx);
      if (left.length) out.push(makeLine(blockNum, parNum, lineNum, left, page.pageIndex));
      if (right.length) out.push(makeLine(blockNum, parNum, lineNum * 1000 + 1, right, page.pageIndex));
    } else {
      out.push(makeLine(blockNum, parNum, lineNum, words, page.pageIndex));
    }
  }
  out.sort((a, b) => a.top - b.top || a.left - b.left);
  return dropRunningHeaders(out, page.height);
}

export function medianBodyHeight(lines) {
  const heights = lines.filter((l) => l.words.length).map((l) => l.median_height);
  return heights.length ? median(heights) : 15;
}

function dropRunningHeaders(lines, pageHeight) {
  if (!lines.length) return lines;
  const out = [...lines];
  const bodyH = medianBodyHeight(out);
  const topCutoff = Math.round(pageHeight * 0.10);
  const bottomCutoff = Math.round(pageHeight * 0.90);
  const looksLikeHeader = (ln) => {
    if (ln.text.length >= 60) return false;
    if (ln.median_height > bodyH * 1.25) return false; // spare chapter headings
    return true;
  };
  while (out.length && out[0].top <= topCutoff && looksLikeHeader(out[0])) out.shift();
  while (out.length && out[out.length - 1].bottom >= bottomCutoff && looksLikeHeader(out[out.length - 1])) {
    const tail = out[out.length - 1];
    const tailText = tail.text.trim();
    if (/^\d+$/.test(tailText) || tailText.length < 30) out.pop();
    else break;
  }
  return out;
}

/** Wrap-continuation text join. Mirrors Python's `_join_wrapped`. */
export function joinWrapped(prev, nxt) {
  const p = prev.replace(/\s+$/, "");
  const n = nxt.replace(/^\s+/, "");
  if (p.endsWith("-") && n && /[a-z]/.test(n[0])) return p.slice(0, -1) + n;
  if (!p) return n;
  if (!n) return p;
  return p + " " + n;
}
