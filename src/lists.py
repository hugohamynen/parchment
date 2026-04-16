"""Nested list detection: roman-numeral parents with lettered children.

Given the line stream of a page, identify contiguous list regions, bin the
marker x-coordinates into outer vs inner, and build a two-level ListItem
tree.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .lines import Line


ROMAN_LINE_RE = re.compile(r"^\(?(?P<m>[ivxlIVXL]{1,6})[\).]\s+(?P<rest>.*)$")
ALPHA_LINE_RE = re.compile(r"^\((?P<m>[a-zA-Z])\)\s+(?P<rest>.*)$")
ALPHA_BARE_RE = re.compile(r"^(?P<m>[a-hjklmnpqrt])\)\s+(?P<rest>.*)$")


@dataclass
class ListItem:
    marker: str              # "i", "ii", "a" — normalised, no brackets
    marker_style: str        # "roman" or "alpha"
    text: str
    children: List["ListItem"] = field(default_factory=list)


def _match_list_marker(line: Line) -> Optional[Tuple[str, str, str]]:
    if not line.words:
        return None
    first = line.words[0].text
    text = line.text
    m = ROMAN_LINE_RE.match(text)
    if m:
        marker = m.group("m").lower()
        if set(marker).issubset(set("ivxl")):
            return ("roman", marker, m.group("rest"))
    m = ALPHA_LINE_RE.match(text)
    if m:
        return ("alpha", m.group("m").lower(), m.group("rest"))
    if re.match(r"^[a-z]\)$", first):
        rest = line.text[len(first):].lstrip()
        return ("alpha", first[0].lower(), rest)
    return None


def _bin_indents(items: List[Line]) -> dict:
    lefts = sorted({ln.left for ln in items})
    if not lefts:
        return {}
    if len(lefts) == 1:
        return {lefts[0]: 0}
    gaps = [(lefts[i + 1] - lefts[i], i) for i in range(len(lefts) - 1)]
    gaps.sort(reverse=True)
    split_idx = gaps[0][1]
    left_bin = set(lefts[: split_idx + 1])
    return {lv: (0 if lv in left_bin else 1) for lv in lefts}


def _join_wrapped(prev: str, nxt: str) -> str:
    prev = prev.rstrip()
    nxt = nxt.lstrip()
    if prev.endswith("-") and nxt and nxt[0].islower():
        return prev[:-1] + nxt
    if not prev:
        return nxt
    if not nxt:
        return prev
    return prev + " " + nxt


def detect_lists(
    lines: List[Line],
) -> Tuple[List[Tuple[int, int]], List[List[ListItem]]]:
    """Identify contiguous list regions in the line stream.

    Returns a tuple (ranges, list_groups):
    - ranges: list of (start_idx, end_idx_exclusive) slices that belong to lists.
    - list_groups: parallel list where each element is a list of top-level
      ListItem objects for that region.
    """
    candidates: List[Tuple[int, Line, str, str, str]] = []
    for idx, line in enumerate(lines):
        hit = _match_list_marker(line)
        if hit:
            style, marker, rest = hit
            candidates.append((idx, line, style, marker, rest))

    if not candidates:
        return [], []

    bin_map = _bin_indents([ln for _, ln, *_ in candidates])
    outer_lefts = [c[1].left for c in candidates if bin_map.get(c[1].left, 0) == 0]
    inner_lefts = [c[1].left for c in candidates if bin_map.get(c[1].left, 0) == 1]
    outer_mean = statistics.mean(outer_lefts) if outer_lefts else 0
    inner_mean = statistics.mean(inner_lefts) if inner_lefts else outer_mean
    single_level = abs(inner_mean - outer_mean) < 40

    runs: List[List[int]] = []
    current: List[int] = []
    prev_cand_idx = -10
    for cand_i, (line_idx, *_rest) in enumerate(candidates):
        if current and line_idx - prev_cand_idx > 8:
            runs.append(current)
            current = []
        current.append(cand_i)
        prev_cand_idx = line_idx
    if current:
        runs.append(current)

    ranges: List[Tuple[int, int]] = []
    list_groups: List[List[ListItem]] = []

    inner_threshold = (inner_mean if not single_level else outer_mean) - 20

    for run in runs:
        start_line = candidates[run[0]][0]
        last_marker_line_idx = candidates[run[-1]][0]

        end_line = last_marker_line_idx + 1
        while end_line < len(lines):
            ln = lines[end_line]
            if ln.left < inner_threshold:
                break
            end_line += 1
            if end_line - last_marker_line_idx > 25:
                break
        ranges.append((start_line, end_line))

        marker_info = {
            candidates[ci][0]: (candidates[ci][2], candidates[ci][3], candidates[ci][4])
            for ci in run
        }

        top_items: List[ListItem] = []
        current_parent: Optional[ListItem] = None
        prev_item_ref: Optional[ListItem] = None

        for li in range(start_line, end_line):
            ln = lines[li]
            if li in marker_info:
                style, marker, rest = marker_info[li]
                level = 0 if single_level else bin_map.get(ln.left, 0)
                item = ListItem(marker=marker, marker_style=style, text=rest.strip())
                if level == 0:
                    top_items.append(item)
                    current_parent = item
                    prev_item_ref = item
                else:
                    if current_parent is None:
                        top_items.append(item)
                        prev_item_ref = item
                    else:
                        current_parent.children.append(item)
                        prev_item_ref = item
            else:
                if prev_item_ref is not None:
                    prev_item_ref.text = _join_wrapped(prev_item_ref.text, ln.text)

        list_groups.append(top_items)

    return ranges, list_groups
