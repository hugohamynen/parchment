#!/usr/bin/env python3
"""Parchment — convert a scanned book PDF into an EPUB 3 file.

CLI entry point. Prints one-line-per-stage progress to stdout.

Usage:
    python convert.py input.pdf [-o output.epub] [--dpi 300] [--lang eng]
                                [--ocr-engine tesseract|vision] [--llm-cleanup]

See README.md for setup and troubleshooting.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import sys
import time
from typing import List

# Keep startup fast: do the heavy imports lazily inside main() after argparse.


BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
RESET = "\033[0m"


def _supports_color() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _bold(s: str) -> str:
    return f"{BOLD}{s}{RESET}" if _supports_color() else s


def _dim(s: str) -> str:
    return f"{DIM}{s}{RESET}" if _supports_color() else s


def _red(s: str) -> str:
    return f"{RED}{s}{RESET}" if _supports_color() else s


def _print_stage(idx: int, total: int, label: str, suffix: str = "") -> None:
    """Single updating line per stage. We use \r when the same stage updates."""
    head = _bold(f"[{idx}/{total}] {label.ljust(28)}")
    print(f"{head} {_dim(suffix)}")


def _derive_output_path(input_path: str, explicit: str | None) -> str:
    if explicit:
        return explicit
    stem = pathlib.Path(input_path).stem
    return f"{stem}.epub"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="convert.py",
        description=(
            "Parchment: turn a scanned PDF into a readable EPUB. "
            "Runs offline with Tesseract by default."
        ),
    )
    p.add_argument("input", help="Path to the source PDF (scanned book pages).")
    p.add_argument(
        "-o",
        "--output",
        default=None,
        help="Where to write the EPUB. Defaults to <input-stem>.epub in the current folder.",
    )
    p.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="Rasterization DPI before OCR (higher = slower but cleaner). Default 300.",
    )
    p.add_argument(
        "--lang",
        default="eng",
        help="Tesseract language code. Default 'eng'. Use 'eng+deu' for mixed.",
    )
    p.add_argument(
        "--ocr-engine",
        choices=["tesseract", "vision"],
        default="tesseract",
        help="OCR engine. 'vision' uses Apple Vision via pyobjc (macOS only, stretch).",
    )
    p.add_argument(
        "--llm-cleanup",
        action="store_true",
        help="Optional post-OCR cleanup via Claude Haiku. Requires ANTHROPIC_API_KEY.",
    )
    p.add_argument(
        "--title",
        default=None,
        help="Override book title (defaults to the input filename stem).",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    input_path = args.input
    if not pathlib.Path(input_path).exists():
        print(_red(f"error: input file not found: {input_path}"), file=sys.stderr)
        return 2

    if args.ocr_engine == "vision":
        print(
            _red(
                "Apple Vision backend is not yet implemented in this build. "
                "Use --ocr-engine tesseract (default)."
            ),
            file=sys.stderr,
        )
        return 2

    # Lazy imports for faster --help.
    from src.ocr import rasterize, preprocess, ocr_page
    from src.structure import build_chapters
    from src.epub_builder import build_epub, summarize

    output_path = _derive_output_path(input_path, args.output)
    title = args.title or pathlib.Path(input_path).stem.replace("-", " ").replace("_", " ")

    t0 = time.time()
    total_stages = 4

    # Stage 1: rasterize.
    _print_stage(1, total_stages, "Rasterizing PDF...", "(this reads the scan at 300 DPI)")
    images = rasterize(input_path, dpi=args.dpi)
    _print_stage(1, total_stages, "Rasterizing PDF...", f"{len(images)}/{len(images)} pages")

    # Stage 2: OCR.
    _print_stage(2, total_stages, "Running OCR...", f"0/{len(images)} pages")
    pages = []
    confs: List[float] = []
    for idx, raw in enumerate(images):
        cleaned = preprocess(raw)
        page = ocr_page(cleaned, page_index=idx, lang=args.lang)
        pages.append(page)
        if page.mean_conf:
            confs.append(page.mean_conf)
        _print_stage(
            2,
            total_stages,
            "Running OCR...",
            f"{idx + 1}/{len(images)} pages (avg conf: {int(sum(confs) / max(1, len(confs)))}%)",
        )

    # Stage 3: structure detection.
    _print_stage(3, total_stages, "Detecting structure...", "")
    chapters = build_chapters(
        pages,
        source_title=title,
        source_filename=pathlib.Path(input_path).name,
    )
    counts = summarize(chapters)
    _print_stage(
        3,
        total_stages,
        "Detecting structure...",
        f"{counts['paragraphs']} paragraphs, {counts['lists']} nested list(s)",
    )

    # Optional: LLM cleanup.
    if args.llm_cleanup:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print(
                _red(
                    "--llm-cleanup requires the ANTHROPIC_API_KEY environment variable. "
                    "Skipping cleanup."
                ),
                file=sys.stderr,
            )
        else:
            try:
                from src.llm_cleanup import cleanup_chapters

                cleanup_chapters(chapters)
            except ImportError:
                print(
                    _red(
                        "Optional dependency 'anthropic' not installed. "
                        "Run: pip install anthropic"
                    ),
                    file=sys.stderr,
                )

    # Stage 4: write EPUB.
    _print_stage(4, total_stages, "Writing EPUB...", f"-> {output_path}")
    build_epub(chapters, output_path, source_name=title)
    elapsed = time.time() - t0

    summary_bits = [
        f"{counts['chapters']} chapter{'s' if counts['chapters'] != 1 else ''}",
        f"{counts['paragraphs']} paragraphs",
    ]
    if counts["lists"]:
        summary_bits.append(
            f"{counts['lists']} list with {counts['top_items']} items + {counts['sub_items']} sub-items"
        )

    print(f"Wrote {output_path} ({', '.join(summary_bits)}) in {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
