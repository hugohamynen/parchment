"""Ground-truth phrases and structural expectations per sample PDF.

Derived from the spec's `## Ground Truth Snippets` section. Phrase thresholds
live next to each phrase: narrow-cell sub-list items are 0.75, everything
else is 0.85.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class Phrase:
    text: str
    threshold: float = 0.85
    tag: str = "body"  # body | top_item | sub_item | epigraph


# ---------------------------------------------------------------------------
# sample-page-76.pdf
# ---------------------------------------------------------------------------

PAGE_76_PHRASES: List[Phrase] = [
    # Body
    Phrase("piece of equipment it really was", 0.85, "body"),
    Phrase("no common or garden, or even garden-centre, wheelbarrow", 0.85, "body"),
    Phrase("navvy barrow", 0.85, "body"),
    Phrase("the gentlemen of that profession", 0.85, "body"),
    Phrase("dog's bollocks", 0.85, "body"),
    Phrase("Well, it was riddled with faults:", 0.85, "body"),
    Phrase("It seemed to me, in short, a remarkably primitive derivation", 0.85, "body"),
    Phrase("thousands of years since its first", 0.85, "body"),
    # Top-level list items (roman)
    Phrase("It had a wheel that was", 0.85, "top_item"),
    Phrase(
        "It had thin, tubular legs that again sank in soft ground, ruined lawns, and caused the thing to fall over",
        0.85,
        "top_item",
    ),
    Phrase("It had a folded steel body with four faults of its own", 0.85, "top_item"),
    # Sub-items under i) — narrow cells, fuzzy threshold
    Phrase("unstable when carrying heavy loads", 0.75, "sub_item"),
    Phrase("prone to punctures", 0.75, "sub_item"),
    Phrase("inclined to sink in soft ground", 0.75, "sub_item"),
    Phrase("likely to dig ruts in your lawn", 0.75, "sub_item"),
    # Sub-items under iii)
    Phrase("hard, sharp edges that bashed your legs and smashed", 0.75, "sub_item"),
    Phrase("when you filled it with cement it dribbled out through the cracks", 0.75, "sub_item"),
    Phrase("cement", 0.75, "sub_item"),  # "cement left in it stuck to the steel sides" — forgiving fragment
    Phrase("an open shape so that when you filled it with cement it slopped", 0.75, "sub_item"),
]

# ---------------------------------------------------------------------------
# sample-chapter-8.pdf
# ---------------------------------------------------------------------------

CHAPTER_8_PHRASES: List[Phrase] = [
    Phrase("8", 0.85, "chapnum"),
    Phrase("In the land of the blind", 0.85, "title"),
    Phrase("Thank you, no", 0.85, "epigraph"),
    Phrase("quite happy in the gardening market", 0.85, "epigraph"),
    Phrase("Jeremy Fry", 0.85, "epigraph"),
    Phrase("vegetable garden", 0.85, "epigraph"),
    Phrase(
        "After this amazing weekend I could hardly wait to get back to the office in Corsham",
        0.85,
        "body",
    ),
    Phrase("horrible though it was", 0.85, "body"),
    Phrase("unusual feeling for me", 0.85, "body"),
    Phrase("growing tired of life at Kirk-Dyson", 0.75, "body"),  # OCR hyphenation varies
    Phrase("termination of my relationship with the company", 0.85, "body"),
    Phrase("six months before", 0.85, "body"),
    Phrase("Boards of directors are predictable like that", 0.85, "body"),
]


EXPECTED_SAMPLES = {
    "sample-page-76": PAGE_76_PHRASES,
    "sample-chapter-8": CHAPTER_8_PHRASES,
}
