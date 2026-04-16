// Nested list detection: JS port of src/lists.py.
//
// Given a page's line stream, find contiguous list regions, bin marker
// x-coordinates into outer vs inner, and build a two-level ListItem tree.
//
// NOTE on sort-fix: after grouping, each sub-list's children are sorted by
// marker letter. The Python pipeline had a known bug where sub-items could
// render out of alpha order (e.g. b, a, c, d) if the outer roman item wrapped
// across multiple OCR lines; the sort below fixes that by construction.

import { mean, joinWrapped } from "./lines.js";

const ROMAN_LINE_RE = /^\(?(?<m>[ivxlIVXL]{1,6})[\).]\s+(?<rest>.*)$/;
const ALPHA_LINE_RE = /^\((?<m>[a-zA-Z])\)\s+(?<rest>.*)$/;

function matchListMarker(line) {
  if (!line.words.length) return null;
  const first = line.words[0].text;
  const text = line.text;
  const rm = text.match(ROMAN_LINE_RE);
  if (rm) {
    const marker = rm.groups.m.toLowerCase();
    if ([...marker].every((c) => "ivxl".includes(c))) {
      return { style: "roman", marker, rest: rm.groups.rest };
    }
  }
  const am = text.match(ALPHA_LINE_RE);
  if (am) return { style: "alpha", marker: am.groups.m.toLowerCase(), rest: am.groups.rest };
  if (/^[a-z]\)$/.test(first)) {
    const rest = line.text.slice(first.length).replace(/^\s+/, "");
    return { style: "alpha", marker: first[0].toLowerCase(), rest };
  }
  return null;
}

function binIndents(items) {
  const lefts = [...new Set(items.map((l) => l.left))].sort((a, b) => a - b);
  if (!lefts.length) return new Map();
  const map = new Map();
  if (lefts.length === 1) { map.set(lefts[0], 0); return map; }
  const gaps = lefts.slice(0, -1).map((l, i) => ({ gap: lefts[i + 1] - l, i }));
  gaps.sort((a, b) => b.gap - a.gap);
  const splitIdx = gaps[0].i;
  const leftBin = new Set(lefts.slice(0, splitIdx + 1));
  for (const lv of lefts) map.set(lv, leftBin.has(lv) ? 0 : 1);
  return map;
}

export function detectLists(lines) {
  const candidates = [];
  for (let i = 0; i < lines.length; i++) {
    const hit = matchListMarker(lines[i]);
    if (hit) candidates.push({ idx: i, line: lines[i], ...hit });
  }
  if (!candidates.length) return { ranges: [], listGroups: [] };

  const binMap = binIndents(candidates.map((c) => c.line));
  const outerLefts = candidates.filter((c) => binMap.get(c.line.left) === 0).map((c) => c.line.left);
  const innerLefts = candidates.filter((c) => binMap.get(c.line.left) === 1).map((c) => c.line.left);
  const outerMean = outerLefts.length ? mean(outerLefts) : 0;
  const innerMean = innerLefts.length ? mean(innerLefts) : outerMean;
  const singleLevel = Math.abs(innerMean - outerMean) < 40;

  const runs = [];
  let current = [];
  let prevCandLineIdx = -10;
  for (let ci = 0; ci < candidates.length; ci++) {
    const lineIdx = candidates[ci].idx;
    if (current.length && lineIdx - prevCandLineIdx > 8) {
      runs.push(current);
      current = [];
    }
    current.push(ci);
    prevCandLineIdx = lineIdx;
  }
  if (current.length) runs.push(current);

  const ranges = [];
  const listGroups = [];
  const innerThreshold = (singleLevel ? outerMean : innerMean) - 20;

  for (const run of runs) {
    const startLine = candidates[run[0]].idx;
    const lastMarkerLineIdx = candidates[run[run.length - 1]].idx;

    let endLine = lastMarkerLineIdx + 1;
    while (endLine < lines.length) {
      const ln = lines[endLine];
      if (ln.left < innerThreshold) break;
      endLine += 1;
      if (endLine - lastMarkerLineIdx > 25) break;
    }
    ranges.push([startLine, endLine]);

    const markerInfo = new Map();
    for (const ci of run) {
      const c = candidates[ci];
      markerInfo.set(c.idx, { style: c.style, marker: c.marker, rest: c.rest });
    }

    const topItems = [];
    let currentParent = null;
    let prevItemRef = null;

    for (let li = startLine; li < endLine; li++) {
      const ln = lines[li];
      if (markerInfo.has(li)) {
        const { style, marker, rest } = markerInfo.get(li);
        const level = singleLevel ? 0 : (binMap.get(ln.left) ?? 0);
        const item = { marker, marker_style: style, text: rest.trim(), children: [] };
        if (level === 0) {
          topItems.push(item);
          currentParent = item;
          prevItemRef = item;
        } else if (!currentParent) {
          topItems.push(item);
          prevItemRef = item;
        } else {
          currentParent.children.push(item);
          prevItemRef = item;
        }
      } else if (prevItemRef) {
        prevItemRef.text = joinWrapped(prevItemRef.text, ln.text);
      }
    }

    // Sort sub-items by marker letter to work around the Python ordering bug.
    for (const it of topItems) {
      if (it.children.length > 1) {
        it.children.sort((a, b) => a.marker.localeCompare(b.marker));
      }
    }

    listGroups.push(topItems);
  }

  return { ranges, listGroups };
}
