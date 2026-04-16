"""Extract plaintext + structure from an EPUB file for evaluation.

We intentionally rely on `zipfile` + `xml.etree.ElementTree` so the harness
has no deps outside the Python standard library except lxml (already a
project dep used by ebooklib).
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional

try:
    from lxml import etree as LET
    HAS_LXML = True
except ImportError:  # pragma: no cover
    import xml.etree.ElementTree as LET  # type: ignore
    HAS_LXML = False


XHTML_NS = "http://www.w3.org/1999/xhtml"


@dataclass
class ListNode:
    cls: str = ""
    items: List["ListItemNode"] = field(default_factory=list)


@dataclass
class ListItemNode:
    text: str = ""
    children: List[ListNode] = field(default_factory=list)


@dataclass
class ParsedDoc:
    filename: str
    plaintext: str
    headings: List[Dict[str, str]] = field(default_factory=list)  # [{level:h1, text:...}]
    paragraphs: List[Dict[str, str]] = field(default_factory=list)  # [{text, cls, italic}]
    lists: List[ListNode] = field(default_factory=list)


@dataclass
class EpubContent:
    xhtml_files: List[str]
    zip_names: List[str]
    docs: List[ParsedDoc]
    has_mimetype: bool
    has_container_xml: bool
    has_opf: bool
    opf_has_title: bool
    opf_has_language: bool
    opf_has_identifier: bool
    has_nav_or_ncx: bool
    nav_has_entry: bool
    parse_errors: List[str]


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _text_of(el) -> str:
    """Concatenate all text in subtree, preserving whitespace."""
    if el is None:
        return ""
    parts: List[str] = []
    if getattr(el, "text", None):
        parts.append(el.text)
    for child in list(el):
        parts.append(_text_of(child))
        if getattr(child, "tail", None):
            parts.append(child.tail)
    return "".join(parts)


def _parse_list(el) -> ListNode:
    cls = el.attrib.get("class", "")
    node = ListNode(cls=cls)
    for child in list(el):
        if _strip_ns(child.tag) == "li":
            item = ListItemNode(text="")
            # Collect item's direct text (before nested ol).
            bits: List[str] = []
            if child.text:
                bits.append(child.text)
            for sub in list(child):
                if _strip_ns(sub.tag) == "ol":
                    item.children.append(_parse_list(sub))
                else:
                    bits.append(_text_of(sub))
                if getattr(sub, "tail", None):
                    bits.append(sub.tail)
            item.text = re.sub(r"\s+", " ", "".join(bits)).strip()
            node.items.append(item)
    return node


def parse_xhtml(content: bytes, filename: str) -> ParsedDoc:
    try:
        if HAS_LXML:
            tree = LET.fromstring(content)
        else:
            tree = LET.fromstring(content)
    except Exception as exc:  # noqa: BLE001
        return ParsedDoc(filename=filename, plaintext=f"<parse error: {exc}>", headings=[], paragraphs=[], lists=[])

    doc = ParsedDoc(filename=filename, plaintext="")
    plaintext_parts: List[str] = []
    # Iterate body children.
    body = None
    for el in tree.iter():
        if _strip_ns(el.tag) == "body":
            body = el
            break
    if body is None:
        body = tree

    for node in body.iter():
        tag = _strip_ns(node.tag)
        if tag in ("h1", "h2", "h3"):
            text = re.sub(r"\s+", " ", _text_of(node)).strip()
            doc.headings.append({"level": tag, "text": text})
            plaintext_parts.append(text)
        elif tag == "p":
            cls = node.attrib.get("class", "")
            text = re.sub(r"\s+", " ", _text_of(node)).strip()
            italic = False
            # Check for <em> child or inline style.
            for sub in node.iter():
                if _strip_ns(sub.tag) == "em":
                    italic = True
                    break
            style = node.attrib.get("style", "")
            if "italic" in style.lower():
                italic = True
            doc.paragraphs.append({"text": text, "class": cls, "italic": italic})
            plaintext_parts.append(text)
        elif tag == "ol":
            # top-level only: skip nested ols handled by _parse_list
            parent = node.getparent() if hasattr(node, "getparent") else None
            if parent is not None and _strip_ns(parent.tag) == "li":
                continue
            list_node = _parse_list(node)
            doc.lists.append(list_node)

            def _collect_list_text(ln: ListNode, out: List[str]):
                for it in ln.items:
                    out.append(it.text)
                    for child in it.children:
                        _collect_list_text(child, out)
            _collect_list_text(list_node, plaintext_parts)

    doc.plaintext = "\n".join(p for p in plaintext_parts if p)
    return doc


def load_epub(path: str) -> EpubContent:
    errors: List[str] = []
    try:
        zf = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, FileNotFoundError) as exc:
        return EpubContent(
            xhtml_files=[], zip_names=[], docs=[],
            has_mimetype=False, has_container_xml=False, has_opf=False,
            opf_has_title=False, opf_has_language=False, opf_has_identifier=False,
            has_nav_or_ncx=False, nav_has_entry=False,
            parse_errors=[f"not-a-zip: {exc}"],
        )
    names = zf.namelist()
    has_mimetype = "mimetype" in names
    has_container_xml = any(n.endswith("META-INF/container.xml") for n in names) or "META-INF/container.xml" in names
    opf_files = [n for n in names if n.endswith(".opf")]
    has_opf = bool(opf_files)

    opf_has_title = opf_has_language = opf_has_identifier = False
    if has_opf:
        try:
            opf_content = zf.read(opf_files[0])
            tree = LET.fromstring(opf_content)
            for el in tree.iter():
                tag = _strip_ns(el.tag)
                if tag == "title" and (el.text or "").strip():
                    opf_has_title = True
                elif tag == "language" and (el.text or "").strip():
                    opf_has_language = True
                elif tag == "identifier" and (el.text or "").strip():
                    opf_has_identifier = True
        except Exception as exc:  # noqa: BLE001
            errors.append(f"opf-parse: {exc}")

    nav_files = [n for n in names if n.endswith("nav.xhtml")]
    ncx_files = [n for n in names if n.endswith(".ncx")]
    has_nav_or_ncx = bool(nav_files or ncx_files)
    nav_has_entry = False
    for nf in (nav_files + ncx_files):
        try:
            c = zf.read(nf)
            t = LET.fromstring(c)
            for el in t.iter():
                tag = _strip_ns(el.tag)
                if tag in ("a", "content"):
                    nav_has_entry = True
                    break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"nav-parse: {exc}")

    xhtml_files = [n for n in names if n.endswith(".xhtml") and "nav" not in n.lower()]
    docs: List[ParsedDoc] = []
    for xf in xhtml_files:
        try:
            content = zf.read(xf)
            docs.append(parse_xhtml(content, xf))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"xhtml-parse {xf}: {exc}")

    zf.close()
    return EpubContent(
        xhtml_files=xhtml_files,
        zip_names=names,
        docs=docs,
        has_mimetype=has_mimetype,
        has_container_xml=has_container_xml,
        has_opf=has_opf,
        opf_has_title=opf_has_title,
        opf_has_language=opf_has_language,
        opf_has_identifier=opf_has_identifier,
        has_nav_or_ncx=has_nav_or_ncx,
        nav_has_entry=nav_has_entry,
        parse_errors=errors,
    )
