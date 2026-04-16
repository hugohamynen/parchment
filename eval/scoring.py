"""Scoring utilities for the Parchment eval harness.

Keeps the run_eval.py orchestrator short: fuzzy phrase matching plus the
per-dimension score functions live here.
"""

from __future__ import annotations

import difflib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .expected_phrases import Phrase
from .extract_epub_text import EpubContent, ListNode, ParsedDoc, load_epub


# ---------------------------------------------------------------------------
# Fuzzy matching
# ---------------------------------------------------------------------------

def normalize(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[\u2018\u2019\u201c\u201d`]", "'", s)
    s = re.sub(r"[\u2013\u2014]", "-", s)
    s = re.sub(r"[\u2026]", "...", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def fuzzy_find(phrase: str, haystack: str) -> float:
    """Best match score of `phrase` within `haystack` via SequenceMatcher."""
    p = normalize(phrase)
    h = normalize(haystack)
    if not p or not h:
        return 0.0
    if p in h:
        return 1.0
    plen = len(p)
    hlen = len(h)
    step = max(1, plen // 4)
    best = 0.0
    for start in range(0, max(1, hlen - plen + 1), step):
        segment = h[start : start + plen + 15]
        score = difflib.SequenceMatcher(None, p, segment).ratio()
        if score > best:
            best = score
            if best >= 0.999:
                break
    return best


# ---------------------------------------------------------------------------
# Dimension 1 — text fidelity
# ---------------------------------------------------------------------------

def score_text_fidelity(phrases: List[Phrase], plaintext: str) -> Dict:
    details = []
    hits = 0
    for p in phrases:
        score = fuzzy_find(p.text, plaintext)
        matched = score >= p.threshold
        if matched:
            hits += 1
        details.append(
            {
                "phrase": p.text,
                "tag": p.tag,
                "threshold": p.threshold,
                "score": round(score, 3),
                "matched": matched,
            }
        )
    return {"found": hits, "expected": len(phrases), "details": details}


# ---------------------------------------------------------------------------
# Dimension 2 — structural formatting
# ---------------------------------------------------------------------------

def _collect_paragraphs(docs: List[ParsedDoc]) -> List[Dict]:
    return [p for d in docs for p in d.paragraphs]


def _collect_headings(docs: List[ParsedDoc]) -> List[Dict]:
    return [h for d in docs for h in d.headings]


def _collect_lists(docs: List[ParsedDoc]) -> List[ListNode]:
    return [ls for d in docs for ls in d.lists]


def structural_checks_page76(docs: List[ParsedDoc]) -> Dict:
    paragraphs = _collect_paragraphs(docs)
    body_p = [p for p in paragraphs if (p.get("class", "") or "") == ""]
    lists = _collect_lists(docs)
    check_a = 2 <= len(body_p) <= 6
    check_e = any(len(ls.items) >= 3 for ls in lists)

    roman_list = None
    for ls in lists:
        if len(ls.items) >= 3:
            roman_list = ls
            break

    check_f = False
    if roman_list is not None:
        try:
            first_children = [
                kid
                for child in roman_list.items[0].children
                for kid in child.items
            ]
            third_children = [
                kid
                for child in roman_list.items[2].children
                for kid in child.items
            ]
            check_f = len(first_children) >= 3 and len(third_children) >= 3
        except IndexError:
            check_f = False

    return {
        "A_paragraphs_joined": check_a,
        "A_body_p_count": len(body_p),
        "E_top_list_present": check_e,
        "F_nested_children_present": check_f,
    }


def structural_checks_chap8(docs: List[ParsedDoc]) -> Dict:
    headings = _collect_headings(docs)
    paragraphs = _collect_paragraphs(docs)

    check_b = any(
        normalize("in the land of the blind") in normalize(h["text"])
        and h["level"] in ("h1", "h2")
        for h in headings
    )
    check_c = any(normalize(h["text"]).strip() == "8" for h in headings) or any(
        (p.get("class", "") == "chapnum") and ("8" in p["text"])
        for p in paragraphs
    )

    check_d = False
    for p in paragraphs:
        if "gardening market" in normalize(p["text"]):
            if p.get("italic") or "epigraph" in (p.get("class", "") or ""):
                check_d = True
                break

    body_p = [p for p in paragraphs if (p.get("class", "") or "") == ""]
    return {
        "B_title_is_heading": check_b,
        "C_chapter_number_distinct": check_c,
        "D_epigraph_italic": check_d,
        "body_paragraph_count": len(body_p),
        "body_paragraph_ok": len(body_p) >= 3,
    }


def combine_structural(samples_epub: Dict[str, Dict]) -> Dict:
    weights = {"A": 0.15, "B": 0.15, "C": 0.10, "D": 0.15, "E": 0.20, "F": 0.25}
    achieved: Dict[str, float] = {}
    p76 = samples_epub.get("sample-page-76", {}).get("structural", {})
    c8 = samples_epub.get("sample-chapter-8", {}).get("structural", {})
    if p76.get("A_paragraphs_joined"):
        achieved["A"] = weights["A"]
    if c8.get("B_title_is_heading"):
        achieved["B"] = weights["B"]
    if c8.get("C_chapter_number_distinct"):
        achieved["C"] = weights["C"]
    if c8.get("D_epigraph_italic"):
        achieved["D"] = weights["D"]
    if p76.get("E_top_list_present"):
        achieved["E"] = weights["E"]
    if p76.get("F_nested_children_present"):
        achieved["F"] = weights["F"]
    return {
        "score": round(sum(achieved.values()) * 10, 2),
        "checks_passed": list(achieved.keys()),
        "checks": {**p76, **c8},
    }


# ---------------------------------------------------------------------------
# Dimension 3 — EPUB validity
# ---------------------------------------------------------------------------

def _run_epubcheck(epub_path: str) -> Dict:
    tool = shutil.which("epubcheck")
    if not tool:
        return {"available": False, "errors": 0, "warnings": 0, "output": ""}
    try:
        res = subprocess.run(
            [tool, epub_path], capture_output=True, text=True, timeout=60
        )
        out = (res.stdout or "") + (res.stderr or "")
        err = len(re.findall(r"\bERROR\b", out))
        warn = len(re.findall(r"\bWARNING\b", out))
        return {
            "available": True,
            "errors": err,
            "warnings": warn,
            "output": out[-2000:],
        }
    except Exception as exc:  # noqa: BLE001
        return {"available": True, "errors": 1, "warnings": 0, "output": str(exc)}


def score_epub_validity(epub_path: str) -> Dict:
    c: EpubContent = load_epub(epub_path)
    if not c.zip_names:
        return {
            "score": 0.0,
            "opens": False,
            "epubcheck_errors": 0,
            "sub_checks": {
                "zip": False,
                "opf": False,
                "toc": False,
                "xhtml": False,
                "epubcheck": False,
            },
        }
    sub = {
        "zip": c.has_mimetype and c.has_container_xml and c.has_opf,
        "opf": c.opf_has_title and c.opf_has_language and c.opf_has_identifier,
        "toc": c.has_nav_or_ncx and c.nav_has_entry,
        "xhtml": bool(c.xhtml_files) and not any(
            "<parse error" in d.plaintext for d in c.docs
        ),
    }
    epubcheck = _run_epubcheck(epub_path)
    sub["epubcheck"] = epubcheck["available"] and epubcheck["errors"] == 0

    weights = {"zip": 0.2, "opf": 0.2, "toc": 0.2, "xhtml": 0.2, "epubcheck": 0.2}
    total = sum(w for k, w in weights.items() if sub.get(k))
    if not epubcheck["available"] and all(sub[k] for k in ("zip", "opf", "toc", "xhtml")):
        total += 0.1  # half-credit when epubcheck isn't installed

    return {
        "score": round(total * 10, 2),
        "opens": sub["zip"] and sub["xhtml"],
        "epubcheck_errors": epubcheck.get("errors", 0),
        "epubcheck_available": epubcheck["available"],
        "sub_checks": sub,
    }


# ---------------------------------------------------------------------------
# Dimension 4 — Usability
# ---------------------------------------------------------------------------

def score_usability(repo_root: Path) -> Dict:
    readme = repo_root / "README.md"
    reqs = repo_root / "requirements.txt"
    checks: Dict[str, bool] = {}
    checks["readme_exists"] = readme.exists() and readme.stat().st_size > 200
    checks["requirements_exists"] = reqs.exists() and reqs.stat().st_size > 10
    readme_text = readme.read_text(encoding="utf-8") if checks["readme_exists"] else ""
    checks["mentions_brew"] = (
        "brew install" in readme_text
        and "tesseract" in readme_text
        and "poppler" in readme_text
    )

    help_cmd = subprocess.run(
        [sys.executable, str(repo_root / "convert.py"), "--help"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=15,
    )
    help_text = help_cmd.stdout or ""
    checks["help_text"] = (
        "usage" in help_text.lower() and "--output" in help_text and "--dpi" in help_text
    )

    ocr_file = repo_root / "src" / "ocr.py"
    ocr_text = ocr_file.read_text(encoding="utf-8") if ocr_file.exists() else ""
    checks["errors_actionable"] = "Install with: brew install" in ocr_text

    checks["readme_llm_flag"] = (
        "ANTHROPIC_API_KEY" in readme_text and "--llm-cleanup" in readme_text
    )

    weights = {
        "readme_exists": 0.2,
        "requirements_exists": 0.2,
        "mentions_brew": 0.15,
        "help_text": 0.15,
        "errors_actionable": 0.15,
        "readme_llm_flag": 0.15,
    }
    total = sum(weights[k] for k, v in checks.items() if v)
    return {"score": round(total * 10, 2), "checks": checks, "notes": []}
