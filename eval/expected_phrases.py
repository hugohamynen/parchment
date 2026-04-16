"""Ground-truth phrases and structural expectations for the Alice sample.

The sample PDF (`examples/sample-alice-combined.pdf`) is a 2-page synthetic scan
made from public-domain text (Alice's Adventures in Wonderland, 1865) plus an
original nested-list passage written to exercise list-detection heuristics.

Phrase thresholds are attached per phrase: narrow-cell sub-list items use 0.75,
everything else 0.85.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Phrase:
    text: str
    threshold: float = 0.85
    tag: str = "body"  # body | top_item | sub_item | epigraph | chapnum | title


# ---------------------------------------------------------------------------
# sample-alice-combined.pdf  (page 1 + page 2)
# ---------------------------------------------------------------------------

ALICE_PHRASES: List[Phrase] = [
    # Chapter opener (page 1)
    Phrase("II", 0.85, "chapnum"),
    Phrase("The Pool of Tears", 0.85, "title"),
    # Epigraph (italic, page 1)
    Phrase("Curiouser and curiouser", 0.85, "epigraph"),
    Phrase("more than nine feet high", 0.75, "epigraph"),
    # Body (page 1)
    Phrase("forgot how to speak good English", 0.85, "body"),
    Phrase("opening out like the largest telescope", 0.85, "body"),
    Phrase("put on your shoes and stockings", 0.85, "body"),
    Phrase("nothing more happened", 0.85, "body"),
    Phrase("forgotten the little golden key", 0.85, "body"),
    # Body intro to list (page 2)
    Phrase("rules of the croquet-ground", 0.85, "body"),
    # Top-level list items (roman numerals, page 2)
    Phrase("balls were live hedgehogs", 0.85, "top_item"),
    Phrase("mallets were flamingoes", 0.85, "top_item"),
    Phrase("hoops were playing-card soldiers", 0.85, "top_item"),
    # Sub-items under i)
    Phrase("unrolling themselves", 0.75, "sub_item"),
    Phrase("wandering off towards the flowerbeds", 0.75, "sub_item"),
    Phrase("glowering at the Queen", 0.75, "sub_item"),
    # Sub-items under iii)
    Phrase("bending themselves double at inconvenient moments", 0.75, "sub_item"),
    Phrase("wandering off to fetch tea", 0.75, "sub_item"),
    # Body after list (page 2)
    Phrase("never tumbled down the rabbit-hole", 0.85, "body"),
    Phrase("It was the White Rabbit", 0.85, "body"),
    Phrase("as sure as ferrets are ferrets", 0.85, "body"),
]


EXPECTED_SAMPLES: Dict[str, List[Phrase]] = {
    "sample-alice-combined": ALICE_PHRASES,
}
