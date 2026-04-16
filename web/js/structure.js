// Block classification and chapter assembly: JS port of src/structure.py.
//
// Input : per-page OCR records
// Output: chapters (with Block[]) plus a summary counter.
//
// Thresholds mirror the Python version exactly so both pipelines stay in
// step on the sample PDFs.

import { linesFromPage, medianBodyHeight, median, joinWrapped } from "./lines.js";
import { detectLists } from "./lists.js";

/** @typedef {{
 *   kind: "h1"|"h2"|"paragraph"|"epigraph"|"chapnum"|"list",
 *   text?: string,
 *   items?: any[],
 *   sourcePage?: number,
 * }} Block */

export function classifyBlocks(page, lines, excludeRanges = []) {
  const excluded = new Set();
  for (const [s, e] of excludeRanges) {
    for (let i = s; i < e; i++) excluded.add(i);
  }

  const bodyH = medianBodyHeight(lines);
  const blocks = [];
  let curLines = [];
  let curKind = "paragraph";

  const flush = () => {
    if (!curLines.length) return;
    let text = "";
    for (const ln of curLines) text = joinWrapped(text, ln.text);
    const trimmed = text.trim();
    if (trimmed) blocks.push({ kind: curKind, text: trimmed, sourcePage: page.pageIndex });
    curLines = [];
    curKind = "paragraph";
  };

  // Compute a gap threshold across non-excluded lines.
  const gaps = [];
  let prevBottom = null;
  for (let i = 0; i < lines.length; i++) {
    if (excluded.has(i)) { prevBottom = lines[i].bottom; continue; }
    if (prevBottom != null) {
      const gap = lines[i].top - prevBottom;
      if (gap > 0) gaps.push(gap);
    }
    prevBottom = lines[i].bottom;
  }
  const medianGap = gaps.length ? median(gaps) : 10;
  const gapThreshold = Math.max(6, medianGap * 1.4);

  let prevLine = null;
  for (let i = 0; i < lines.length; i++) {
    if (excluded.has(i)) { flush(); prevLine = null; continue; }
    const ln = lines[i];

    const hRatio = bodyH > 0 ? ln.median_height / bodyH : 1.0;
    let isHeading = hRatio >= 1.8 && ln.text.length < 80;
    let isSubheading = !isHeading && hRatio >= 1.45 && ln.text.length < 80;
    if (isHeading || isSubheading) {
      const sameBlock = lines.filter((x) => x.block_num === ln.block_num);
      if (sameBlock.length > 3) { isHeading = false; isSubheading = false; }
    }

    if (isHeading || isSubheading) {
      flush();
      const stripped = ln.text.trim();
      if (isHeading && stripped.length <= 3 && /\d/.test(stripped)) {
        blocks.push({ kind: "chapnum", text: stripped, sourcePage: page.pageIndex });
      } else {
        blocks.push({
          kind: isHeading ? "h1" : "h2",
          text: stripped,
          sourcePage: page.pageIndex,
        });
      }
      prevLine = null;
      continue;
    }

    if (prevLine) {
      const vgap = ln.top - prevLine.bottom;
      const prevText = prevLine.text.replace(/\s+$/, "");
      if (vgap > gapThreshold) {
        flush();
      } else if ((ln.left - prevLine.left) >= bodyH * 1.0 && /[.!?:]$/.test(prevText)) {
        flush();
      }
    }

    curLines.push(ln);
    prevLine = ln;
  }
  flush();
  return blocks;
}

/** Mark the short paragraph immediately after a heading as an epigraph. */
export function detectItalicBlocks(blocks) {
  const paras = blocks.filter((b) => b.kind === "paragraph");
  if (paras.length < 2) return;

  for (let i = 0; i < blocks.length; i++) {
    const b = blocks[i];
    if (b.kind !== "paragraph") continue;
    let prevIsHeading = false;
    for (let j = i - 1; j >= 0; j--) {
      if (["h1", "h2", "chapnum"].includes(blocks[j].kind)) { prevIsHeading = true; break; }
      if (["paragraph", "epigraph", "list"].includes(blocks[j].kind)) break;
    }
    if (!prevIsHeading) continue;
    const following = blocks.slice(i + 1).filter((x) => x.kind === "paragraph").map((x) => x.text.length);
    if (!following.length) break;
    const medFollowing = median(following);
    if (b.text.length < medFollowing * 0.85 && b.text.length < 400) b.kind = "epigraph";
    break;
  }
}

function approxBlockTops(lines, target) {
  if (target <= 0 || !lines.length) return new Array(target).fill(0);
  if (target === 1) return [lines[0].top];
  const gaps = lines.slice(0, -1).map((ln, i) => ({ gap: lines[i + 1].top - ln.bottom, i }));
  gaps.sort((a, b) => b.gap - a.gap);
  const splitPoints = gaps.slice(0, target - 1).map((g) => g.i + 1).sort((a, b) => a - b);
  const tops = [];
  let prev = 0;
  for (const sp of splitPoints) {
    if (prev < lines.length) tops.push(lines[prev].top);
    prev = sp;
  }
  if (prev < lines.length) tops.push(lines[prev].top);
  while (tops.length < target) tops.push(lines[lines.length - 1].top);
  return tops.slice(0, target);
}

function blocksWithLists(page, lines, listRanges, listGroups) {
  const nonList = classifyBlocks(page, lines, listRanges);
  if (!listGroups.length) return nonList;

  const excluded = new Set();
  for (const [s, e] of listRanges) for (let i = s; i < e; i++) excluded.add(i);
  const available = lines.filter((_, i) => !excluded.has(i));
  const tops = approxBlockTops(available, nonList.length);

  const events = nonList.map((b, i) => ({ y: tops[i], block: b }));
  for (let k = 0; k < listRanges.length; k++) {
    const [start] = listRanges[k];
    const y = start < lines.length ? lines[start].top : 1e9;
    events.push({ y, block: { kind: "list", items: listGroups[k], sourcePage: page.pageIndex } });
  }
  events.sort((a, b) => a.y - b.y);
  return events.map((e) => e.block);
}

function detectChapterFromName(name) {
  if (!name) return null;
  const m1 = name.match(/chapter[-_\s]*(\d+)/i);
  if (m1) return m1[1];
  const m2 = name.match(/chap[-_\s]*(\d+)/i);
  if (m2) return m2[1];
  return null;
}

export function buildChapters(pages, sourceTitle, sourceFilename = "") {
  const allBlocks = [];
  for (let pi = 0; pi < pages.length; pi++) {
    const page = pages[pi];
    const lines = linesFromPage(page);
    const { ranges, listGroups } = detectLists(lines);
    const pageBlocks = blocksWithLists(page, lines, ranges, listGroups);

    if (pi === 0 && pageBlocks.length && ["h1", "h2"].includes(pageBlocks[0].kind)) {
      const num = detectChapterFromName(sourceFilename);
      if (num) pageBlocks.unshift({ kind: "chapnum", text: num, sourcePage: page.pageIndex });
    }
    for (const b of pageBlocks) allBlocks.push(b);
  }

  detectItalicBlocks(allBlocks);

  let chapNumber = null;
  for (const b of allBlocks) {
    if (b.kind === "chapnum") { chapNumber = b.text; break; }
  }

  let title = sourceTitle;
  for (const b of allBlocks) {
    if (b.kind === "h1" || b.kind === "h2") {
      title = b.text.replace(/[.…\s]+$/, "");
      break;
    }
  }

  return [{ title, number: chapNumber, blocks: allBlocks }];
}

/** Return count summary for the UI stats block. */
export function summarize(chapters) {
  let paragraphs = 0, headings = 0, lists = 0, topItems = 0, subItems = 0;
  for (const ch of chapters) {
    for (const b of ch.blocks) {
      if (b.kind === "paragraph" || b.kind === "epigraph") paragraphs += 1;
      else if (b.kind === "h1" || b.kind === "h2") headings += 1;
      else if (b.kind === "list") {
        lists += 1;
        for (const it of b.items) {
          topItems += 1;
          subItems += (it.children || []).length;
        }
      }
    }
  }
  return { paragraphs, headings, lists, topItems, subItems };
}
