// UI state machine and event wiring.
//
// States: idle -> running -> done (or error). Each state owns one <section>
// inside <main class="app">; switching state swaps the `hidden` attribute.
//
// The pipeline is loaded lazily the first time the user picks a file so the
// idle page stays light.

const state = {
  current: "idle",
  pipeline: null,
  lastBlobUrl: null,
};

const el = {
  banner: document.getElementById("banner"),
  stages: {
    idle: document.getElementById("stage-idle"),
    running: document.getElementById("stage-running"),
    done: document.getElementById("stage-done"),
    error: document.getElementById("stage-error"),
  },
  dropzone: document.getElementById("dropzone"),
  fileInput: document.getElementById("file-input"),
  sampleBtn: document.getElementById("sample-btn"),
  resetBtn: document.getElementById("reset-btn"),
  errorReset: document.getElementById("error-reset"),
  errorFilename: document.getElementById("error-filename"),
  errorMessage: document.getElementById("error-message"),
  errorHint: document.getElementById("error-hint"),
  runningFilename: document.getElementById("running-filename"),
  thumbs: document.getElementById("thumbs"),
  stats: document.getElementById("stats"),
  downloadLink: document.getElementById("download-link"),
  downloadName: document.getElementById("download-name"),
  steps: {
    rasterize: document.querySelector('[data-step="rasterize"]'),
    ocr: document.querySelector('[data-step="ocr"]'),
    structure: document.querySelector('[data-step="structure"]'),
    epub: document.querySelector('[data-step="epub"]'),
  },
};

const BANNER_KEY = "parchment:ocr-data-seen";
if (!localStorage.getItem(BANNER_KEY)) el.banner.hidden = false;

// ----- Stage switching --------------------------------------------------

function show(stage) {
  state.current = stage;
  for (const [name, node] of Object.entries(el.stages)) {
    node.hidden = name !== stage;
  }
}

// ----- Dropzone & file picker ------------------------------------------

function bindDropzone() {
  const dz = el.dropzone;
  dz.addEventListener("click", () => el.fileInput.click());
  dz.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      el.fileInput.click();
    }
  });

  ["dragenter", "dragover"].forEach((type) =>
    dz.addEventListener(type, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dz.classList.add("is-hover");
    })
  );
  ["dragleave", "drop"].forEach((type) =>
    dz.addEventListener(type, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dz.classList.remove("is-hover");
    })
  );

  dz.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) handleFile(file);
  });

  el.fileInput.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) handleFile(file);
    // Reset so the same file can be picked again after a convert-another.
    e.target.value = "";
  });
}

function bindButtons() {
  el.sampleBtn.addEventListener("click", handleSample);
  el.resetBtn.addEventListener("click", resetToIdle);
  el.errorReset.addEventListener("click", resetToIdle);
}

async function handleSample() {
  // Try a colocated copy (works on GitHub Pages when `web/` is the site root)
  // then fall back to the repo-relative path (works when the whole repo is
  // served and `web/` is a subdirectory).
  const candidates = ["examples/sample-alice-combined.pdf", "../examples/sample-alice-combined.pdf"];
  let lastErr = "";
  for (const url of candidates) {
    try {
      const res = await fetch(url);
      if (!res.ok) { lastErr = `fetch ${url} → ${res.status}`; continue; }
      const blob = await res.blob();
      const file = new File([blob], "sample-alice-combined.pdf", { type: "application/pdf" });
      handleFile(file);
      return;
    } catch (err) {
      lastErr = err.message;
    }
  }
  showError(
    "sample-alice-combined.pdf",
    lastErr || "Sample fetch failed.",
    "The bundled sample isn't reachable. If you're running via file://, serve the folder over http instead.",
  );
}

// ----- Running state helpers -------------------------------------------

function resetSteps() {
  for (const [, node] of Object.entries(el.steps)) {
    node.classList.remove("is-active", "is-done");
    node.querySelector(".step__fill").style.right = "100%";
    node.querySelector(".step__detail").textContent = "";
  }
  el.thumbs.innerHTML = "";
}

function setStep(stepName, { progress = 0, detail = "", active = false, done = false } = {}) {
  const node = el.steps[stepName];
  if (!node) return;
  if (active) node.classList.add("is-active");
  if (done) {
    node.classList.remove("is-active");
    node.classList.add("is-done");
  }
  const pct = Math.max(0, Math.min(1, progress));
  node.querySelector(".step__fill").style.right = `${(1 - pct) * 100}%`;
  if (detail) node.querySelector(".step__detail").textContent = detail;
}

function friendlyOcrStatus(status) {
  if (!status) return "";
  if (status.indexOf("loading") !== -1) return "loading OCR data";
  if (status.indexOf("initializing") !== -1) return "initializing";
  if (status.indexOf("recognizing") !== -1) return "recognizing";
  return status;
}

// ----- Error plumbing --------------------------------------------------

function showError(filename, message, hint = "") {
  el.errorFilename.textContent = filename || "";
  el.errorMessage.textContent = message || "Something went wrong.";
  el.errorHint.textContent = hint || "";
  show("error");
}

function resetToIdle() {
  if (state.lastBlobUrl) {
    URL.revokeObjectURL(state.lastBlobUrl);
    state.lastBlobUrl = null;
  }
  el.stats.innerHTML = "";
  el.downloadName.textContent = "";
  show("idle");
}

// ----- The main handler -------------------------------------------------

async function handleFile(file) {
  if (!file) return;
  if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
    showError(file.name, "That file isn't a PDF.",
      "Parchment only converts PDF files. Other document types aren't supported.");
    return;
  }

  resetSteps();
  el.runningFilename.textContent = file.name;
  show("running");

  // Lazy-load the pipeline module.
  if (!state.pipeline) {
    try {
      state.pipeline = await import("./pipeline.js");
    } catch (err) {
      showError(file.name, "Couldn't load the pipeline modules.",
        "Check your network connection and reload the page.");
      return;
    }
  }

  setStep("rasterize", { active: true });
  let result;
  try {
    result = await state.pipeline.convert(file, {
      sourceName: file.name,
      onStage: handleStage,
      onThumbnail: appendThumbnail,
    });
  } catch (err) {
    console.error(err);
    let hint = "";
    const msg = err && err.message ? String(err.message) : "Conversion failed.";
    if (/language.*data|traineddata|fetch/i.test(msg)) {
      hint = "OCR data failed to load. Check your connection and reload the page.";
    } else if (/password|encrypted/i.test(msg)) {
      hint = "This PDF is encrypted. Remove the password first, then try again.";
    } else if (/invalid\s*pdf|corrupt/i.test(msg)) {
      hint = "The PDF appears to be corrupt or not a valid PDF file.";
    }
    showError(file.name, msg, hint);
    return;
  }

  // Banner is only informative for the first successful run.
  localStorage.setItem(BANNER_KEY, "1");
  el.banner.hidden = true;

  // Wire the download + stats.
  const url = URL.createObjectURL(result.blob);
  state.lastBlobUrl = url;
  el.downloadLink.href = url;
  el.downloadLink.download = result.filename;
  el.downloadName.textContent = result.filename;
  renderStats(result.stats);
  show("done");
}

function appendThumbnail(i, dataUrl) {
  const img = document.createElement("img");
  img.className = "thumb";
  img.alt = `Page ${i + 1} preview`;
  img.src = dataUrl;
  el.thumbs.appendChild(img);
  requestAnimationFrame(() => img.classList.add("is-in"));
}

function handleStage(stage, info) {
  switch (stage) {
    case "rasterize":
      setStep("rasterize", {
        active: info.status !== "done",
        done: info.status === "done",
        progress: info.progress || 0,
        detail: info.total ? `${info.current || 0} / ${info.total} pages` : "",
      });
      if (info.status === "done") setStep("ocr", { active: true });
      break;
    case "ocr": {
      const status = friendlyOcrStatus(info.status);
      setStep("ocr", {
        active: info.status !== "done",
        done: info.status === "done",
        progress: info.progress || 0,
        detail:
          info.status === "recognizing" && info.total
            ? `${info.current || 0} / ${info.total} pages`
            : status,
      });
      if (info.status === "done") setStep("structure", { active: true });
      break;
    }
    case "structure":
      setStep("structure", {
        active: info.status !== "done",
        done: info.status === "done",
        progress: info.progress || 0,
        detail: info.status === "done" ? `${info.paragraphs || 0} paragraphs` : "",
      });
      if (info.status === "done") setStep("epub", { active: true });
      break;
    case "epub":
      setStep("epub", {
        active: info.status !== "done",
        done: info.status === "done",
        progress: info.progress || 0,
        detail:
          info.status === "done" && info.bytes
            ? `${formatBytes(info.bytes)}`
            : "",
      });
      break;
  }
}

// ----- Stats rendering --------------------------------------------------

function renderStats(stats) {
  el.stats.innerHTML = "";
  const rows = [
    ["Pages", stats.pages],
    ["Paragraphs", stats.paragraphs],
    ["Headings", stats.headings],
    ["Lists", stats.lists],
    ["Avg OCR confidence", `${Math.round(stats.avgConf || 0)}%`],
  ];
  for (const [k, v] of rows) {
    const wrap = document.createElement("div");
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = String(v);
    wrap.appendChild(dt);
    wrap.appendChild(dd);
    el.stats.appendChild(wrap);
  }
  if (stats.textLayerWarning) {
    const note = document.createElement("div");
    note.style.gridColumn = "1 / -1";
    const dt = document.createElement("dt");
    dt.textContent = "Heads up";
    const dd = document.createElement("dd");
    dd.style.fontSize = "0.95rem";
    dd.style.fontWeight = "400";
    dd.textContent = stats.textLayerWarning;
    note.appendChild(dt);
    note.appendChild(dd);
    el.stats.appendChild(note);
  }
}

function formatBytes(b) {
  if (b > 1024 * 1024) return `${(b / 1024 / 1024).toFixed(2)} MB`;
  if (b > 1024) return `${(b / 1024).toFixed(1)} KB`;
  return `${b} B`;
}

// ----- Init -------------------------------------------------------------

bindDropzone();
bindButtons();
show("idle");
