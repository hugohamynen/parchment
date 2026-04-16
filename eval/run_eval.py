#!/usr/bin/env python3
"""End-to-end evaluation harness for Parchment.

Runs convert.py on the two sample PDFs, parses the resulting EPUBs, and
emits a machine-readable JSON block between the sentinel lines.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from eval.expected_phrases import EXPECTED_SAMPLES  # noqa: E402
from eval.extract_epub_text import load_epub  # noqa: E402
from eval.scoring import (  # noqa: E402
    combine_structural,
    score_epub_validity,
    score_text_fidelity,
    score_usability,
    structural_checks_chap8,
    structural_checks_page76,
)


SAMPLES: List = [
    ("sample-page-76", REPO_ROOT / "examples" / "sample-page-76.pdf", "/tmp/eval-page-76.epub"),
    ("sample-chapter-8", REPO_ROOT / "examples" / "sample-chapter-8.pdf", "/tmp/eval-chapter-8.epub"),
]


def _run_converter(pdf_path: Path, output: str) -> Dict:
    cmd = [sys.executable, str(REPO_ROOT / "convert.py"), str(pdf_path), "-o", output]
    t0 = time.time()
    try:
        res = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        return {
            "returncode": res.returncode,
            "stdout_tail": res.stdout[-500:],
            "stderr_tail": res.stderr[-500:],
            "wall_seconds": round(time.time() - t0, 2),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": -1,
            "stdout_tail": "",
            "stderr_tail": f"TIMEOUT after {exc.timeout}s",
            "wall_seconds": time.time() - t0,
        }


def main() -> int:
    overall: Dict = {
        "samples": {},
        "text_fidelity": {},
        "structural_formatting": {},
        "epub_validity": {},
        "usability": {},
        "weighted_total": 0.0,
        "pass": False,
        "issues": [],
        "fix_suggestions": [],
    }

    # 1. Run converter on both samples.
    for name, pdf, out in SAMPLES:
        overall["samples"][name] = {
            "convert": _run_converter(Path(pdf), out),
            "epub_path": out,
        }

    # 2. Parse EPUBs, score fidelity + structural + validity per sample.
    for name, _, out in SAMPLES:
        epub_content = load_epub(out)
        plaintext = "\n".join(d.plaintext for d in epub_content.docs)
        phrases = EXPECTED_SAMPLES[name]
        overall["samples"][name]["fidelity"] = score_text_fidelity(phrases, plaintext)
        if name == "sample-page-76":
            overall["samples"][name]["structural"] = structural_checks_page76(epub_content.docs)
        else:
            overall["samples"][name]["structural"] = structural_checks_chap8(epub_content.docs)
        overall["samples"][name]["validity"] = score_epub_validity(out)
        overall["samples"][name]["xhtml_files"] = epub_content.xhtml_files
        overall["samples"][name]["parse_errors"] = epub_content.parse_errors

    # 3. Aggregate dimension scores.
    total_found = sum(overall["samples"][n]["fidelity"]["found"] for n, _, _ in SAMPLES)
    total_expected = sum(overall["samples"][n]["fidelity"]["expected"] for n, _, _ in SAMPLES)
    fidelity_ratio = total_found / total_expected if total_expected else 0.0
    overall["text_fidelity"] = {
        "score": round(fidelity_ratio * 10, 2),
        "phrases_found": total_found,
        "phrases_expected": total_expected,
        "per_sample": {
            n: {
                "found": overall["samples"][n]["fidelity"]["found"],
                "expected": overall["samples"][n]["fidelity"]["expected"],
            }
            for n, _, _ in SAMPLES
        },
    }

    overall["structural_formatting"] = combine_structural(overall["samples"])

    val_scores = [overall["samples"][n]["validity"]["score"] for n, _, _ in SAMPLES]
    overall["epub_validity"] = {
        "score": round(sum(val_scores) / len(val_scores), 2) if val_scores else 0.0,
        "opens": all(overall["samples"][n]["validity"]["opens"] for n, _, _ in SAMPLES),
        "epubcheck_errors": sum(
            overall["samples"][n]["validity"]["epubcheck_errors"] for n, _, _ in SAMPLES
        ),
    }

    overall["usability"] = score_usability(REPO_ROOT)

    weighted = (
        0.45 * overall["text_fidelity"]["score"]
        + 0.30 * overall["structural_formatting"]["score"]
        + 0.15 * overall["epub_validity"]["score"]
        + 0.10 * overall["usability"]["score"]
    )
    overall["weighted_total"] = round(weighted, 2)
    gate_fid = overall["text_fidelity"]["score"] >= 6.0
    gate_struct = overall["structural_formatting"]["score"] >= 5.0
    overall["pass"] = weighted >= 8.0 and gate_fid and gate_struct

    if overall["text_fidelity"]["score"] < 6:
        overall["issues"].append("Text fidelity below 6 — OCR may be misreading small text.")
        overall["fix_suggestions"].append("Raise --dpi to 400 or tune preprocess() background normalization.")
    if overall["structural_formatting"]["score"] < 5:
        overall["issues"].append("Structural formatting below 5 — nested list detection likely failing.")
        overall["fix_suggestions"].append("Check x-coordinate binning in src/lists.detect_lists.")
    if overall["epub_validity"]["score"] < 6:
        overall["issues"].append("EPUB validity weak — missing mimetype / OPF / nav.")
    if not overall["usability"]["checks"]["readme_exists"]:
        overall["issues"].append("README.md missing or too short.")

    print("===EVAL_RESULT_START===")
    print(json.dumps(overall, indent=2, default=str))
    print("===EVAL_RESULT_END===")
    return 0 if overall["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
