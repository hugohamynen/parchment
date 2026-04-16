"""Structure detection driver: classify lines as paragraphs vs headings,
detect the epigraph that sits between a chapter heading and the body, and
glue the per-page results into Chapter objects for the EPUB builder.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .lines import Line, lines_from_page, median_body_height
from .lists import ListItem, detect_lists
from .ocr import OCRPage


@dataclass
class Block:
    """A semantic block in the output document."""

    kind: str  # "h1" | "h2" | "paragraph" | "epigraph" | "chapnum" | "list"
    text: str = ""
    items: List[ListItem] = field(default_factory=list)
    source_page: int = 0


@dataclass
class Chapter:
    title: str
    number: Optional[str]
    blocks: List[Block] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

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


def classify_blocks(
    page: OCRPage,
    lines: List[Line],
    exclude_ranges: Optional[List[Tuple[int, int]]] = None,
) -> List[Block]:
    """Classify non-list lines into paragraphs / headings / chapter numbers."""
    excluded = set()
    for start, end in exclude_ranges or []:
        for i in range(start, end):
            excluded.add(i)

    body_h = median_body_height(lines)
    blocks: List[Block] = []
    cur_lines: List[Line] = []
    cur_kind = "paragraph"

    def flush() -> None:
        nonlocal cur_lines, cur_kind
        if not cur_lines:
            return
        text = ""
        for ln in cur_lines:
            text = _join_wrapped(text, ln.text)
        if text.strip():
            blocks.append(
                Block(kind=cur_kind, text=text.strip(), source_page=page.page_index)
            )
        cur_lines = []
        cur_kind = "paragraph"

    gaps: List[int] = []
    prev_bottom: Optional[int] = None
    for i, ln in enumerate(lines):
        if i in excluded:
            prev_bottom = ln.bottom
            continue
        if prev_bottom is not None:
            gap = ln.top - prev_bottom
            if gap > 0:
                gaps.append(gap)
        prev_bottom = ln.bottom
    median_gap = statistics.median(gaps) if gaps else 10
    gap_threshold = max(6, median_gap * 1.4)

    prev_line: Optional[Line] = None
    for i, ln in enumerate(lines):
        if i in excluded:
            flush()
            prev_line = None
            continue

        h_ratio = ln.median_height / body_h if body_h > 0 else 1.0
        is_heading = h_ratio >= 1.8 and len(ln.text) < 80
        is_subheading = (not is_heading) and h_ratio >= 1.45 and len(ln.text) < 80
        if is_heading or is_subheading:
            same_block = [x for x in lines if x.block_num == ln.block_num]
            if len(same_block) > 3:
                is_heading = False
                is_subheading = False

        if is_heading or is_subheading:
            flush()
            stripped = ln.text.strip()
            if is_heading and len(stripped) <= 3 and any(c.isdigit() for c in stripped):
                blocks.append(
                    Block(kind="chapnum", text=stripped, source_page=page.page_index)
                )
            else:
                blocks.append(
                    Block(
                        kind="h1" if is_heading else "h2",
                        text=stripped,
                        source_page=page.page_index,
                    )
                )
            prev_line = None
            continue

        if prev_line is not None:
            vgap = ln.top - prev_line.bottom
            prev_text = prev_line.text.rstrip()
            if vgap > gap_threshold:
                flush()
            elif (ln.left - prev_line.left) >= body_h * 1.0 and prev_text.endswith(
                (".", "!", "?", ":")
            ):
                flush()

        cur_lines.append(ln)
        prev_line = ln

    flush()
    return blocks


def detect_italic_blocks(blocks: List[Block]) -> None:
    """Mark the short paragraph immediately following a heading as an epigraph.

    Heuristic fallback: the epigraph is noticeably shorter than subsequent
    body paragraphs and sits right after an h1 / h2 / chapnum.
    """
    paragraph_blocks = [b for b in blocks if b.kind == "paragraph"]
    if len(paragraph_blocks) < 2:
        return

    for i, b in enumerate(blocks):
        if b.kind != "paragraph":
            continue
        prev_is_heading = False
        for j in range(i - 1, -1, -1):
            if blocks[j].kind in ("h1", "h2", "chapnum"):
                prev_is_heading = True
                break
            if blocks[j].kind in ("paragraph", "epigraph", "list"):
                break
        if not prev_is_heading:
            continue
        following = [len(x.text) for x in blocks[i + 1:] if x.kind == "paragraph"]
        if not following:
            break
        median_following = statistics.median(following)
        if len(b.text) < median_following * 0.85 and len(b.text) < 400:
            b.kind = "epigraph"
        break


# ---------------------------------------------------------------------------
# Chapter assembly
# ---------------------------------------------------------------------------

def _detect_chapter_glyph(page: OCRPage, source_filename: str) -> Optional[str]:
    """Return a chapter number if one can be recovered from the filename.

    We prefer the filename because the sample scans include a stylised
    circled digit that Tesseract reads unreliably. The OCR-based fallback
    is conservative (returns None unless it sees a clear digit in the top
    quarter of the page).
    """
    if source_filename:
        m = re.search(r"chapter[-_\s]*(\d+)", source_filename, re.IGNORECASE)
        if m:
            return m.group(1)
        m = re.search(r"chap[-_\s]*(\d+)", source_filename, re.IGNORECASE)
        if m:
            return m.group(1)

    if page.image is None:
        return None
    try:
        from PIL import Image, ImageOps
        import pytesseract

        crop = page.image.crop((0, 0, page.width, int(page.height * 0.25)))
        inv = ImageOps.invert(crop.convert("L"))
        big = inv.resize((inv.size[0] * 2, inv.size[1] * 2), Image.LANCZOS)
        padded = ImageOps.expand(big, border=30, fill=255)
        for psm in (6, 10, 8):
            text = pytesseract.image_to_string(
                padded,
                config=f"--oem 1 --psm {psm} -c tessedit_char_whitelist=0123456789",
            )
            digits = re.findall(r"\d{1,3}", text or "")
            if digits:
                return digits[0]
    except Exception:
        return None
    return None


def _blocks_with_lists(
    page: OCRPage,
    lines: List[Line],
    list_ranges: List[Tuple[int, int]],
    list_groups: List[List[ListItem]],
) -> List[Block]:
    """Produce an ordered list of Block objects for a page, interleaving
    list blocks back into their source position."""
    non_list_blocks = classify_blocks(page, lines, exclude_ranges=list_ranges)
    if not list_groups:
        return non_list_blocks

    # Approximate each non-list block's top-y by re-chunking the available
    # non-list lines into len(non_list_blocks) groups at the largest gaps.
    excluded = set()
    for s, e in list_ranges:
        for i in range(s, e):
            excluded.add(i)
    available = [ln for i, ln in enumerate(lines) if i not in excluded]
    block_tops = _approx_block_tops(available, len(non_list_blocks))

    events: List[Tuple[int, Block]] = list(zip(block_tops, non_list_blocks))
    for (start, _end), items in zip(list_ranges, list_groups):
        y = lines[start].top if start < len(lines) else 10 ** 9
        events.append((y, Block(kind="list", items=items, source_page=page.page_index)))
    events.sort(key=lambda x: x[0])
    return [b for _, b in events]


def _approx_block_tops(lines: List[Line], target: int) -> List[int]:
    if target <= 0 or not lines:
        return [0] * target
    if target == 1:
        return [lines[0].top]
    gaps = [(lines[i + 1].top - lines[i].bottom, i) for i in range(len(lines) - 1)]
    gaps.sort(reverse=True)
    split_points = sorted(i + 1 for _, i in gaps[: target - 1])
    tops: List[int] = []
    prev = 0
    for sp in split_points:
        if prev < len(lines):
            tops.append(lines[prev].top)
        prev = sp
    if prev < len(lines):
        tops.append(lines[prev].top)
    while len(tops) < target:
        tops.append(lines[-1].top)
    return tops[:target]


def build_chapters(
    pages: List[OCRPage],
    source_title: str,
    source_filename: str = "",
) -> List[Chapter]:
    """Convert OCR pages into a single Chapter with ordered semantic blocks."""
    all_blocks: List[Block] = []

    for page_i, page in enumerate(pages):
        lines = lines_from_page(page)
        list_ranges, list_groups = detect_lists(lines)
        page_blocks = _blocks_with_lists(page, lines, list_ranges, list_groups)

        # On the opening page, try to prepend a recognised chapter number
        # even if the OCR couldn't read the stylised glyph.
        if page_i == 0 and page_blocks and page_blocks[0].kind in ("h1", "h2"):
            num = _detect_chapter_glyph(page, source_filename)
            if num:
                page_blocks.insert(
                    0,
                    Block(kind="chapnum", text=num, source_page=page.page_index),
                )
        all_blocks.extend(page_blocks)

    detect_italic_blocks(all_blocks)

    chap_number: Optional[str] = None
    for b in all_blocks:
        if b.kind == "chapnum" and chap_number is None:
            chap_number = b.text
            break

    title = source_title
    for b in all_blocks:
        if b.kind in ("h1", "h2"):
            title = b.text.rstrip(".… ")
            break

    return [Chapter(title=title, number=chap_number, blocks=all_blocks)]
