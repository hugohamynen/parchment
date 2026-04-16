"""Build an EPUB 3 file from Chapter objects using ebooklib."""

from __future__ import annotations

import html
import os
import pathlib
import re
import uuid
from typing import List

from ebooklib import epub

from .lists import ListItem
from .structure import Block, Chapter


STYLES_FILENAME = "styles.css"


def _load_css() -> str:
    here = pathlib.Path(__file__).parent
    css_path = here / "styles.css"
    if css_path.exists():
        return css_path.read_text(encoding="utf-8")
    return "body { font-family: serif; }"


def _esc(text: str) -> str:
    """HTML-escape and apply small typographic fixes."""
    if not text:
        return ""
    # Common OCR → nicer punctuation. Safe post-pass: these substitutions
    # never destroy list markers (those are stripped before we reach here).
    cleaned = text
    cleaned = cleaned.replace("---", "—").replace("--", "—")
    cleaned = cleaned.replace("...", "…")
    return html.escape(cleaned, quote=False)


def _render_list(items: List[ListItem], indent: int = 0) -> str:
    if not items:
        return ""
    style = items[0].marker_style
    cls = "roman" if style == "roman" else "alpha"
    pad = "  " * indent
    parts: List[str] = [f'{pad}<ol class="{cls}">']
    for item in items:
        inner = _esc(item.text)
        if item.children:
            nested = _render_list(item.children, indent + 2)
            parts.append(f"{pad}  <li>{inner}\n{nested}\n{pad}  </li>")
        else:
            parts.append(f"{pad}  <li>{inner}</li>")
    parts.append(f"{pad}</ol>")
    return "\n".join(parts)


def _render_block(b: Block) -> str:
    if b.kind == "h1":
        return f"<h1>{_esc(b.text)}</h1>"
    if b.kind == "h2":
        return f"<h2>{_esc(b.text)}</h2>"
    if b.kind == "chapnum":
        return f'<p class="chapnum">{_esc(b.text)}</p>'
    if b.kind == "epigraph":
        return f'<p class="epigraph"><em>{_esc(b.text)}</em></p>'
    if b.kind == "list":
        return _render_list(b.items)
    # default: paragraph
    return f"<p>{_esc(b.text)}</p>"


def _chapter_xhtml_body(chapter: Chapter) -> str:
    parts = [_render_block(b) for b in chapter.blocks]
    return "\n".join(p for p in parts if p)


def _safe_title(title: str) -> str:
    # Strip trailing ellipsis and whitespace for nav titles.
    t = re.sub(r"[\u2026.]+$", "", title).strip()
    return t or "Untitled"


def build_epub(
    chapters: List[Chapter],
    output_path: str,
    source_name: str,
    language: str = "en",
) -> None:
    """Write an EPUB 3 file containing the given chapters."""
    book = epub.EpubBook()

    # Metadata.
    book_id = f"parchment-{uuid.uuid4()}"
    book.set_identifier(book_id)
    book.set_title(source_name)
    book.set_language(language)
    book.add_author("Parchment OCR")

    # Stylesheet item.
    css_item = epub.EpubItem(
        uid="style_main",
        file_name=f"style/{STYLES_FILENAME}",
        media_type="text/css",
        content=_load_css(),
    )
    book.add_item(css_item)

    # Build chapter items. ebooklib re-parses get_body_content() during write,
    # so we provide a minimal well-formed XHTML document.
    chapter_items = []
    for idx, chapter in enumerate(chapters, start=1):
        filename = f"chap_{idx:03d}.xhtml"
        title = _safe_title(chapter.title)
        body = _chapter_xhtml_body(chapter)
        if not body.strip():
            body = "<p></p>"
        item = epub.EpubHtml(
            title=title,
            file_name=filename,
            lang=language,
        )
        item.content = body
        item.add_item(css_item)
        book.add_item(item)
        chapter_items.append(item)

    # TOC & spine.
    book.toc = tuple(
        epub.Link(ci.file_name, _safe_title(ch.title), f"chap_{i + 1:03d}")
        for i, (ci, ch) in enumerate(zip(chapter_items, chapters))
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *chapter_items]

    # Ensure output dir exists.
    out_path = pathlib.Path(output_path)
    if out_path.parent and not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)

    epub.write_epub(str(out_path), book, {})


def summarize(chapters: List[Chapter]) -> dict:
    """Return counts for the 'Wrote ... (n chapters, m paragraphs)' summary line."""
    n_chapters = len(chapters)
    n_paragraphs = 0
    n_lists = 0
    n_top_items = 0
    n_sub_items = 0
    for ch in chapters:
        for b in ch.blocks:
            if b.kind == "paragraph":
                n_paragraphs += 1
            elif b.kind == "list":
                n_lists += 1
                for item in b.items:
                    n_top_items += 1
                    n_sub_items += len(item.children)
    return {
        "chapters": n_chapters,
        "paragraphs": n_paragraphs,
        "lists": n_lists,
        "top_items": n_top_items,
        "sub_items": n_sub_items,
    }
