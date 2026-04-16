// EPUB 3 builder. JSZip is loaded via a UMD <script> tag in index.html, so we
// read it from window.JSZip when invoked.
//
// Layout inside the zip (matches the Python output enough that a reader
// treats it as the same shape):
//
//   mimetype                            STORED, first entry, uncompressed
//   META-INF/container.xml
//   OEBPS/content.opf
//   OEBPS/nav.xhtml
//   OEBPS/style/styles.css
//   OEBPS/chap_001.xhtml, chap_002.xhtml, ...
//
// Class names follow the Python styles.css: .chapnum, .epigraph, ol.roman,
// ol.alpha so both outputs render identically.

import { STYLES_CSS } from "./styles-data.js";

function getJSZip() {
  if (typeof window === "undefined" || !window.JSZip) {
    throw new Error("JSZip did not load. Check your network connection and reload.");
  }
  return window.JSZip;
}

function uuid() {
  if (window.crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // Minimal fallback — good enough for a book identifier.
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function escHtml(text) {
  if (!text) return "";
  // Tiny typographic polish — mirrors Python `_esc`.
  const cleaned = text
    .replace(/---/g, "—")
    .replace(/--/g, "—")
    .replace(/\.\.\./g, "…");
  return cleaned
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function renderList(items, indent = 0) {
  if (!items.length) return "";
  const style = items[0].marker_style;
  const cls = style === "roman" ? "roman" : "alpha";
  const pad = "  ".repeat(indent);
  const parts = [`${pad}<ol class="${cls}">`];
  for (const item of items) {
    const inner = escHtml(item.text);
    if (item.children && item.children.length) {
      const nested = renderList(item.children, indent + 2);
      parts.push(`${pad}  <li>${inner}\n${nested}\n${pad}  </li>`);
    } else {
      parts.push(`${pad}  <li>${inner}</li>`);
    }
  }
  parts.push(`${pad}</ol>`);
  return parts.join("\n");
}

function renderBlock(b) {
  switch (b.kind) {
    case "h1": return `<h1>${escHtml(b.text)}</h1>`;
    case "h2": return `<h2>${escHtml(b.text)}</h2>`;
    case "chapnum": return `<p class="chapnum">${escHtml(b.text)}</p>`;
    case "epigraph": return `<p class="epigraph"><em>${escHtml(b.text)}</em></p>`;
    case "list": return renderList(b.items || []);
    default: return `<p>${escHtml(b.text)}</p>`;
  }
}

function chapterXhtml(chapter, cssHref) {
  const body = chapter.blocks.map(renderBlock).filter(Boolean).join("\n") || "<p></p>";
  const title = escHtml(chapter.title || "Untitled");
  return `<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">
  <head>
    <meta charset="utf-8"/>
    <title>${title}</title>
    <link rel="stylesheet" type="text/css" href="${cssHref}"/>
  </head>
  <body>
${body}
  </body>
</html>`;
}

function navXhtml(chapters, cssHref) {
  const items = chapters
    .map((ch, i) => `      <li><a href="chap_${String(i + 1).padStart(3, "0")}.xhtml">${escHtml(ch.title || "Untitled")}</a></li>`)
    .join("\n");
  return `<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">
  <head>
    <meta charset="utf-8"/>
    <title>Contents</title>
    <link rel="stylesheet" type="text/css" href="${cssHref}"/>
  </head>
  <body>
    <nav epub:type="toc" id="toc">
      <h1>Contents</h1>
      <ol>
${items}
      </ol>
    </nav>
  </body>
</html>`;
}

function contentOpf(bookId, title, chapters) {
  const manifestItems = [
    `    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>`,
    `    <item id="css" href="style/styles.css" media-type="text/css"/>`,
    ...chapters.map(
      (_, i) =>
        `    <item id="chap_${String(i + 1).padStart(3, "0")}" href="chap_${String(i + 1).padStart(3, "0")}.xhtml" media-type="application/xhtml+xml"/>`
    ),
  ].join("\n");
  const spineItems = [
    `    <itemref idref="nav"/>`,
    ...chapters.map((_, i) => `    <itemref idref="chap_${String(i + 1).padStart(3, "0")}"/>`),
  ].join("\n");
  const now = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  return `<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id" xml:lang="en">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="pub-id">${bookId}</dc:identifier>
    <dc:title>${escHtml(title)}</dc:title>
    <dc:language>en</dc:language>
    <dc:creator>Parchment OCR</dc:creator>
    <meta property="dcterms:modified">${now}</meta>
  </metadata>
  <manifest>
${manifestItems}
  </manifest>
  <spine>
${spineItems}
  </spine>
</package>`;
}

const CONTAINER_XML = `<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>`;

/**
 * Build an EPUB 3 Blob from the chapter list.
 *
 * Title is shown to the reader app (iBooks, Readium, KOReader, etc.).
 */
export async function buildEpub(chapters, { title }) {
  const JSZip = getJSZip();
  const zip = new JSZip();

  // `mimetype` MUST be the first entry and MUST be stored uncompressed.
  zip.file("mimetype", "application/epub+zip", {
    compression: "STORE",
    compressionOptions: { level: 0 },
  });

  zip.folder("META-INF").file("container.xml", CONTAINER_XML);

  const oebps = zip.folder("OEBPS");
  const cssHref = "style/styles.css";
  oebps.folder("style").file("styles.css", STYLES_CSS);
  oebps.file("nav.xhtml", navXhtml(chapters, cssHref));

  for (let i = 0; i < chapters.length; i++) {
    const filename = `chap_${String(i + 1).padStart(3, "0")}.xhtml`;
    oebps.file(filename, chapterXhtml(chapters[i], cssHref));
  }

  const bookId = `parchment-${uuid()}`;
  oebps.file("content.opf", contentOpf(bookId, title, chapters));

  const blob = await zip.generateAsync({
    type: "blob",
    mimeType: "application/epub+zip",
    compression: "DEFLATE",
    compressionOptions: { level: 6 },
  });
  return blob;
}
