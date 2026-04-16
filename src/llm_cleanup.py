"""Optional post-OCR cleanup via Claude Haiku.

Gated on ANTHROPIC_API_KEY. Not imported unless --llm-cleanup is passed.
"""

from __future__ import annotations

import os
from typing import List

try:
    from anthropic import Anthropic  # type: ignore
    _HAVE_ANTHROPIC = True
except ImportError:  # pragma: no cover
    Anthropic = None  # type: ignore
    _HAVE_ANTHROPIC = False


SYSTEM = (
    "You are a meticulous OCR cleanup assistant. Fix obvious OCR mistakes in "
    "the user's paragraph text ('rn' -> 'm', '0' -> 'o', stray punctuation) "
    "WITHOUT changing meaning, structure, or wording. Return ONLY the corrected "
    "paragraph with no preamble, no quotes, no commentary."
)


def _client():
    if not _HAVE_ANTHROPIC:
        raise ImportError(
            "anthropic package not installed. Run: pip install anthropic"
        )
    return Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


def cleanup_text(text: str) -> str:
    """Send one paragraph to Claude Haiku and return the cleaned version."""
    client = _client()
    msg = client.messages.create(
        model="claude-3-5-haiku-20241022",
        max_tokens=1024,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
    )
    parts = [blk.text for blk in msg.content if getattr(blk, "type", "") == "text"]
    return "".join(parts).strip() or text


def cleanup_chapters(chapters) -> None:
    """Mutate chapter blocks in place, running each paragraph through cleanup_text."""
    for ch in chapters:
        for block in ch.blocks:
            if block.kind in ("paragraph", "epigraph") and block.text:
                try:
                    block.text = cleanup_text(block.text)
                except Exception:
                    # Silently leave original text on any failure; the spec
                    # requires the base converter to work regardless.
                    pass
