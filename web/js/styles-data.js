// EPUB stylesheet, embedded verbatim from src/styles.css.
// Keeping the CSS inline means we don't need a runtime fetch on GitHub Pages
// and the build has no external step.

export const STYLES_CSS = `/* Parchment — EPUB stylesheet. Kept small so every reader app can render it. */

body {
  font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
  font-size: 1em;
  line-height: 1.55;
  margin: 1em;
  color: #1a1a1a;
}

h1, h2, h3 {
  font-family: -apple-system, "Helvetica Neue", "Segoe UI", Arial, sans-serif;
  font-weight: 600;
  line-height: 1.2;
  margin-top: 1.5em;
  margin-bottom: 0.6em;
  color: #111;
}

h1 {
  font-size: 1.75em;
  letter-spacing: -0.01em;
}

h2 {
  font-size: 1.35em;
}

p {
  margin: 0 0 0.9em 0;
  text-align: justify;
  hyphens: auto;
}

.chapnum {
  font-family: -apple-system, "Helvetica Neue", "Segoe UI", Arial, sans-serif;
  font-size: 2.6em;
  font-weight: 700;
  line-height: 1;
  margin: 0.4em 0 0.2em 0;
  color: #2a2a2a;
  text-align: left;
}

.epigraph {
  font-style: italic;
  font-size: 0.95em;
  margin: 1em 2em 1.6em 2em;
  color: #444;
}

.epigraph em {
  font-style: italic;
}

ol {
  margin: 0.8em 0 1em 1.6em;
  padding-left: 0.4em;
}

ol.roman {
  list-style-type: lower-roman;
}

ol.alpha {
  list-style-type: lower-alpha;
  margin-top: 0.3em;
  margin-bottom: 0.3em;
}

li {
  margin: 0.25em 0;
  padding-left: 0.3em;
}

li > ol {
  margin-top: 0.4em;
}
`;
