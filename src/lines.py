"""Line-level OCR primitives: the Line dataclass, page -> lines grouping,
running-header stripping, and the mixed-line split that handles pages where
Tesseract fuses a roman-numeral list item with its adjacent letter item on
the same OCR line.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import List, Optional

from .ocr import OCRPage, Word


@dataclass
class Line:
    """A reading-order OCR line (block, par, line) with aggregated layout."""

    block_num: int
    par_num: int
    line_num: int
    words: List[Word]
    page_index: int

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def left(self) -> int:
        return min(w.left for w in self.words)

    @property
    def right(self) -> int:
        return max(w.right for w in self.words)

    @property
    def top(self) -> int:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> int:
        return max(w.bottom for w in self.words)

    @property
    def median_height(self) -> float:
        return statistics.median(w.height for w in self.words) if self.words else 0.0


def lines_from_page(page: OCRPage) -> List[Line]:
    """Group words into lines by (block, par, line) keys.

    When an OCR line fuses a roman marker and a paren-letter marker (two
    columns ran together), split it into two lines. Running headers and
    footers near the page margins are dropped.
    """
    groups: dict = {}
    for w in page.words:
        key = (w.block_num, w.par_num, w.line_num)
        groups.setdefault(key, []).append(w)

    lines: List[Line] = []
    for key, words in groups.items():
        words.sort(key=lambda x: x.left)
        split_idx = _find_mixed_split(words)
        if split_idx is not None:
            left_words = words[:split_idx]
            right_words = words[split_idx:]
            if left_words:
                lines.append(Line(key[0], key[1], key[2], left_words, page.page_index))
            if right_words:
                lines.append(
                    Line(key[0], key[1], key[2] * 1000 + 1, right_words, page.page_index)
                )
        else:
            lines.append(
                Line(
                    block_num=key[0],
                    par_num=key[1],
                    line_num=key[2],
                    words=words,
                    page_index=page.page_index,
                )
            )
    lines.sort(key=lambda ln: (ln.top, ln.left))
    lines = _drop_running_headers(lines, page.height)
    return lines


def median_body_height(lines: List[Line]) -> float:
    heights = [ln.median_height for ln in lines if ln.words]
    return float(statistics.median(heights)) if heights else 15.0


def _drop_running_headers(lines: List[Line], page_height: int) -> List[Line]:
    """Remove short lines in the very top/bottom of the page that look like
    a running header or footer. Chapter headings (noticeably taller than the
    body) are preserved.
    """
    if not lines:
        return lines
    out = list(lines)
    body_h = median_body_height(out)
    top_cutoff = int(page_height * 0.10)
    bottom_cutoff = int(page_height * 0.90)

    def _looks_like_header(ln: Line) -> bool:
        if len(ln.text) >= 60:
            return False
        if ln.median_height > body_h * 1.25:
            return False
        return True

    while out and out[0].top <= top_cutoff and _looks_like_header(out[0]):
        out.pop(0)
    while out and out[-1].bottom >= bottom_cutoff and _looks_like_header(out[-1]):
        if out[-1].text.strip().isdigit() or len(out[-1].text) < 30:
            out.pop()
        else:
            break
    return out


def _find_mixed_split(words: List[Word]) -> Optional[int]:
    """Return the index in `words` where a roman-marker line transitions into
    an adjacent lettered sub-item (i.e., two columns joined by OCR)."""
    if len(words) < 3:
        return None
    text0 = words[0].text
    if not re.match(r"^\(?[ivxlIVXL]{1,6}[\).]?$", text0):
        return None
    for i in range(1, len(words)):
        t = words[i].text
        if re.match(r"^\([a-zA-Z]\)$", t):
            gap = words[i].left - words[i - 1].right
            if gap > words[i].height * 2:
                return i
    return None
