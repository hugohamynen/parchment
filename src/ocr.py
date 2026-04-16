"""OCR pipeline: rasterize PDF pages, preprocess images, run Tesseract.

Returns word-level layout data (bbox + height + conf) so downstream
structure detection can bin x-coordinates and font sizes.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
from PIL import Image, ImageFilter, ImageOps

try:
    from pdf2image import convert_from_path
    from pdf2image.exceptions import PDFInfoNotInstalledError, PDFPageCountError
except ImportError as exc:  # pragma: no cover
    print("pdf2image not installed. Run: pip install -r requirements.txt", file=sys.stderr)
    raise

try:
    import pytesseract
    from pytesseract import Output
except ImportError as exc:  # pragma: no cover
    print("pytesseract not installed. Run: pip install -r requirements.txt", file=sys.stderr)
    raise


MIN_WORD_CONF = 30
TESSERACT_PSM = 4  # single column of text, variable sizes — best for book pages


@dataclass
class Word:
    """One OCR-recognized token with layout metadata."""
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float
    block_num: int
    par_num: int
    line_num: int
    word_num: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height


@dataclass
class OCRPage:
    """OCR output for a single PDF page."""
    page_index: int  # 0-based
    width: int
    height: int
    words: List[Word] = field(default_factory=list)
    mean_conf: float = 0.0
    image: Optional[Image.Image] = None  # original rasterized image (for region reocr)

    @property
    def line_key_groups(self):
        """Group words by (block, par, line) preserving order."""
        groups: dict = {}
        for w in self.words:
            key = (w.block_num, w.par_num, w.line_num)
            groups.setdefault(key, []).append(w)
        return groups


def _tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def rasterize(pdf_path: str, dpi: int = 300) -> List[Image.Image]:
    """Convert a PDF to a list of PIL images at the given DPI."""
    if not _tesseract_available():
        print(
            "Tesseract not found. Install with: brew install tesseract",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        return convert_from_path(pdf_path, dpi=dpi)
    except PDFInfoNotInstalledError:
        print(
            "Poppler not installed. Install with: brew install poppler",
            file=sys.stderr,
        )
        sys.exit(1)
    except PDFPageCountError as exc:
        print(f"Unable to read PDF ({pdf_path}): {exc}", file=sys.stderr)
        sys.exit(1)


def preprocess(img: Image.Image) -> Image.Image:
    """Clean up a scanned page for OCR.

    Steps: grayscale -> background normalization (large-radius blur subtract)
    -> contrast autoscale -> mild unsharp.

    We intentionally skip binary thresholding; Tesseract 5 prefers grayscale
    with good contrast, and binarization can destroy thin strokes on letters
    like i, l, f.
    """
    gray = img.convert("L")
    arr = np.asarray(gray, dtype=np.float32)

    # Estimate illumination / background by downsampling heavily, blurring, upsampling.
    # Works well on the peach-tinted page-76 scan and the grey-panel chapter-8 scan.
    small = gray.resize((max(1, gray.width // 16), max(1, gray.height // 16)))
    small = small.filter(ImageFilter.GaussianBlur(radius=8))
    bg = small.resize(gray.size, Image.BILINEAR)
    bg_arr = np.asarray(bg, dtype=np.float32)

    # Avoid divide-by-zero; scale so white paper maps to ~255.
    bg_arr = np.clip(bg_arr, 30.0, 255.0)
    normalized = np.clip(arr / bg_arr * 235.0, 0, 255).astype(np.uint8)
    out = Image.fromarray(normalized, mode="L")
    # Autocontrast tightens dynamic range after background division.
    out = ImageOps.autocontrast(out, cutoff=1)
    # Mild sharpening compensates for softened edges from the blur division.
    out = out.filter(ImageFilter.UnsharpMask(radius=1.0, percent=110, threshold=2))
    return out


def ocr_page(
    img: Image.Image,
    page_index: int = 0,
    lang: str = "eng",
    psm: int = TESSERACT_PSM,
) -> OCRPage:
    """Run Tesseract on a preprocessed image, return word-level layout.

    Filters low-confidence word boxes unless they are "gap-fillers" between
    two high-confidence words on the same line.
    """
    config = f"--oem 1 --psm {psm}"
    try:
        data = pytesseract.image_to_data(img, lang=lang, config=config, output_type=Output.DICT)
    except pytesseract.TesseractNotFoundError:
        print(
            "Tesseract not found. Install with: brew install tesseract",
            file=sys.stderr,
        )
        sys.exit(1)

    raw_words: List[Word] = []
    confs: List[float] = []
    for i, text in enumerate(data["text"]):
        t = text.strip() if text else ""
        if not t:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1.0
        w = Word(
            text=t,
            left=int(data["left"][i]),
            top=int(data["top"][i]),
            width=int(data["width"][i]),
            height=int(data["height"][i]),
            conf=conf,
            block_num=int(data["block_num"][i]),
            par_num=int(data["par_num"][i]),
            line_num=int(data["line_num"][i]),
            word_num=int(data["word_num"][i]),
        )
        raw_words.append(w)
        if conf >= 0:
            confs.append(conf)

    kept = _filter_low_confidence(raw_words)
    mean_conf = float(np.mean(confs)) if confs else 0.0
    page = OCRPage(
        page_index=page_index,
        width=img.width,
        height=img.height,
        words=kept,
        mean_conf=mean_conf,
        image=img,
    )
    return page


def _filter_low_confidence(words: List[Word]) -> List[Word]:
    """Keep high-confidence words; allow low-conf words sandwiched between high-conf
    ones on the same line (OCR sometimes underestimates short words like "of", "to")."""
    kept: List[Word] = []
    by_line: dict = {}
    for w in words:
        by_line.setdefault((w.block_num, w.par_num, w.line_num), []).append(w)

    for key, line_words in by_line.items():
        line_words.sort(key=lambda x: x.left)
        n = len(line_words)
        for i, w in enumerate(line_words):
            if w.conf >= MIN_WORD_CONF:
                kept.append(w)
                continue
            # Gap-filler rule: low-conf word surrounded by high-conf neighbours.
            prev_ok = i > 0 and line_words[i - 1].conf >= MIN_WORD_CONF
            next_ok = i < n - 1 and line_words[i + 1].conf >= MIN_WORD_CONF
            if prev_ok and next_ok and len(w.text) >= 1:
                kept.append(w)
    # Restore document order: sort by (block, par, line, word_num)
    kept.sort(key=lambda w: (w.block_num, w.par_num, w.line_num, w.word_num))
    return kept


def run_pipeline(pdf_path: str, dpi: int = 300, lang: str = "eng") -> List[OCRPage]:
    """Rasterize + preprocess + OCR each page. Returns per-page OCRPage records."""
    images = rasterize(pdf_path, dpi=dpi)
    pages: List[OCRPage] = []
    for idx, img in enumerate(images):
        cleaned = preprocess(img)
        page = ocr_page(cleaned, page_index=idx, lang=lang)
        pages.append(page)
    return pages
