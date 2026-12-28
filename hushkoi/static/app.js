"use strict";

const $ = (selector) => document.querySelector(selector);
const esc = (value = "") => String(value).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const icons = {
  add: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  up: '<path d="m6 14 6-6 6 6"/>',
  down: '<path d="m6 10 6 6 6-6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  circle: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  alert: '<path d="M12 8v5m0 3h.01M10 4 3 17a2 2 0 0 0 2 3h14a2 2 0 0 0 2-3L14 4a2.3 2.3 0 0 0-4 0Z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  upload: '<path d="M12 16V4m-4 4 4-4 4 4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
  download: '<path d="M12 4v12m-4-4 4 4 4-4M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2"/>',
  file: '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a2 2 0 0 1 2-2Z"/><path d="M14 3v6h5M8 13h8m-8 4h6"/>',
  scan: '<path d="M4 9V5a1 1 0 0 1 1-1h4m6 0h4a1 1 0 0 1 1 1v4m0 6v4a1 1 0 0 1-1 1h-4m-6 0H5a1 1 0 0 1-1-1v-4M4 12h16m-13-3h10m-10 6h10"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
  shield: '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
  moon: '<path d="M20.9 13.4A9 9 0 0 1 10.6 3.1a9 9 0 1 0 10.3 10.3Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="m10 3-.5 2.4-1.8 1-2.3-.8-2 3.4 1.9 1.7v2.4l-1.9 1.7 2 3.4 2.3-.8 1.8 1 .5 2.6h4l.5-2.6 1.8-1 2.3.8 2-3.4-1.9-1.7v-2.4l1.9-1.7-2-3.4-2.3.8-1.8-1L14 3Z"/>',
  cross: '<path d="m6 6 12 12M18 6 6 18"/>',
  rect: '<rect x="4" y="5" width="16" height="14" rx="2" stroke-dasharray="3 2"/><path d="M10 12h4m-2-2v4"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  trash: '<path d="M4 7h16m-14 0 1 13h10l1-13M9 7V4h6v3m-5 3v6m4-6v6"/>',
  edit: '<path d="m4 16-1 5 5-1L20 8l-4-4L4 16Zm9-9 4 4"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  chip: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3"/>',
  box: '<path d="M3 8h18v12H3zM2 4h20v4H2zM10 12h4"/>',
};
const icon = (name) => `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || ""}</svg>`;
const button = (action, label, symbol = "", kind = "secondary", extra = "") =>
  `<button type="button" class="button ${kind}" data-action="${action}" ${extra}>${symbol ? icon(symbol) : ""}${esc(label)}</button>`;
const iconButton = (action, label, symbol, extra = "") =>
  `<button type="button" class="icon-button small" data-action="${action}" title="${esc(label)}" aria-label="${esc(label)}" ${extra}>${icon(symbol)}</button>`;
const disabled = (condition) => condition ? "disabled" : "";

let workspace = { documents: [], model: { status: "waiting" }, downloads: [] };
let csrf = "", categories = {}, docId = "", pageIndex = 0, page = null, pageLoad = 0;
let flow = "review", draw = false, selected = "", filter = "", theme = "";
let uploading = false, acting = false, dragging = null, canvasKey = "", poll = null;
let dpi = 300;
let selectedBox = 0, overview = new Map(), overviewLoad = 0;
let accepted = false, noticeText = "", noticeError = false;
// Keep naming usable in an open workspace served by the previous backend.
const tabRegionNames = new Map();

const active = () => workspace.documents.find((entry) => entry.id === docId);
const blocking = () => workspace.documents.some((entry) => entry.status !== "ready" || entry.total !== entry.reviewed);
const queued = () => workspace.documents.some((entry) => ["queued", "canceled"].includes(entry.status));
const busy = () => Boolean(workspace.busy || uploading || acting);
const pagePath = () => `/api/documents/${docId}/pages/${pageIndex}`;
const markById = (id) => page?.findings.find((mark) => mark.id === id);
const category = (key) => categories[key] || key;
const regionName = (mark) => mark.label ?? tabRegionNames.get(mark.id)?.name ?? "";
const prettyBytes = (bytes) => bytes >= 1024 ** 2 ? `${(bytes / 1024 ** 2).toFixed(1)} MiB` : `${Math.max(1, Math.round(bytes / 1024))} KiB`;
const modelNames = {
  ready: "Privacy Filter ready", waiting: "Privacy Filter on standby", loading: "Initializing Privacy Filter",
  missing: "Model unavailable · local rules", rules: "Local rules only", error: "Model initialization failed",
};
const statuses = {
  queued: "Queued", processing: "Processing", ready: "Ready", failed: "Failed",
  canceled: "Canceled", locked: "Password required",
};
const decisionLabels = { pending: "Needs review", approved: "Will redact", rejected: "Stays visible" };

async function api(path, options = {}) {
  const method = options.method || "GET";
  const headers = new Headers(options.headers || {});
  if (method !== "GET") headers.set("X-Hushkoi-CSRF", csrf);
  let body = options.body;
  if (body && !(body instanceof File)) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(body);
  }
  const response = await fetch(path, { method, headers, body, cache: "no-store", credentials: "same-origin" });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "The local request failed.");
  }
  if (response.status === 204) return null;
  return options.plain ? response.text() : response.json();
}

function notice(message, error = false) {
  noticeText = message;
  noticeError = error;
  renderNotice();
}

function renderNotice() {
  $("#notice").innerHTML = noticeText ? `<div class="banner ${noticeError ? "error" : ""}">
    ${icon(noticeError ? "alert" : "circle")} <span>${esc(noticeText)}</span>
    <button data-action="dismiss" aria-label="Dismiss message">${icon("cross")}</button></div>` : "";
}

function updateState(next) {
  if (!next?.documents) return;
  const old = active();
  workspace = next;
  if (!active()) {
    docId = (workspace.documents.find((doc) => doc.status === "ready") || workspace.documents[0])?.id || "";
    pageIndex = 0;
    resetPage();
  } else if (active()?.status !== "ready" || old?.status !== "ready") {
    resetPage();
  }
  render();
  if (!workspace.busy && !page && active()?.status === "ready") loadPage();
  if (workspace.busy) schedulePoll();
}

function schedulePoll() {
  clearTimeout(poll);
  poll = setTimeout(async () => {
    try {
      const state = await api("/api/state");
      updateState(state);
      if (!state.busy && state.message && !noticeText) notice(state.message);
    } catch (error) {
      notice(error.message, true);
    }
  }, 550);
}

function setTheme(value) {
  theme = value;
  document.documentElement.dataset.theme = theme;
  $("#theme").innerHTML = icon(theme === "dark" ? "sun" : "moon");
  $("#theme").title = theme === "dark" ? "Use light theme" : "Use dark theme";
}

function render() {
  $("#navigation").innerHTML = `
    <button class="nav-button" data-action="review" ${flow === "review" ? 'aria-current="step"' : ""}>${icon("scan")} Review</button>
    <button class="nav-button" data-action="export" ${flow === "export" ? 'aria-current="step"' : ""}>${icon("download")} Export</button>`;
  $("#heading").textContent = flow === "review" ? "Document workspace" : "Export workspace";
  $("#subheading").textContent = flow === "review"
    ? "Sanitize sensitive PDFs before sharing them with an AI assistant."
    : "Review the final output and download sanitized copies.";
  $("#workspace-actions").innerHTML = flow === "review"
    ? button("upload", "Add PDFs", "add", "secondary", disabled(busy())) +
      button("export", "Review export", "arrow", "primary")
    : button("review", "Back to review", "left");
  $("#review-workspace").hidden = flow !== "review";
  $("#export-workspace").hidden = flow !== "export";
  if (flow === "review") {
    renderDocuments();
    renderPreview();
    renderInspector();
  } else {
    renderExport();
  }
  renderStatus();
}

function renderDocuments() {
  const docs = workspace.documents;
  const done = docs.filter((entry) => entry.status === "ready").length;
  $("#document-count").textContent = docs.length;
  $("#drop").classList.toggle("disabled", busy());
  $("#drop").setAttribute("aria-disabled", String(busy()));
  $("#drop").innerHTML = `${icon("upload")}<strong>${uploading ? "Adding documents…" : "Drop PDFs here"}</strong><span>or click to browse</span>`;
  const list = $("#document-list");
  list.innerHTML = docs.length ? docs.map((entry) => {
    const status = entry.status;
    const hint = status === "ready" ? `${entry.total} ${entry.total === 1 ? "page" : "pages"} · ${entry.findings} findings · ${entry.seconds}s`
      : status === "processing" && entry.total ? `Processing ${entry.done}/${entry.total} pages` : statuses[status];
    const state = status === "ready" ? (entry.reviewed < entry.total ? "scan" : "circle")
      : ["failed", "locked"].includes(status) ? "alert" : "clock";
    return `<div class="doc-entry">
      <button type="button" class="doc-row" data-action="select-document" data-id="${entry.id}" title="${esc(entry.name)}"
        aria-current="${entry.id === docId}"><span class="doc-icon">${icon("file")}</span>
        <span class="doc-text"><strong>${esc(entry.name)}</strong><small>${esc(hint)}</small></span>
        <span class="doc-state ${state === "alert" ? "error" : state === "circle" ? "" : "pending"}">${icon(state)}</span></button>
      ${iconButton("remove-document", `Remove ${entry.name}`, "trash", `data-id="${entry.id}" ${disabled(busy())}`)}
      </div>`;
  }).join("") : '<p class="list-empty">No documents in this batch.</p>';
  const current = workspace.stage === "scan" && workspace.busy ? workspace.progress : done;
  const total = workspace.stage === "scan" && workspace.busy ? workspace.target : docs.length;
  $("#batch").innerHTML = `<div class="batch-meta"><strong>Batch progress</strong><span>${current} / ${total} processed</span></div>
    <progress value="${current}" max="${Math.max(total, 1)}" aria-label="Batch progress"></progress>`
    + (workspace.busy ? button("cancel", "Cancel processing", "cross", "secondary wide")
      : button("scan", "Scan documents", "scan", "primary wide", disabled(!queued() || busy())));
}

function emptyIllustration() {
  return `<div class="illustration" aria-hidden="true"><div class="illus-paper"><div class="illus-lines">
    <i></i><i></i><i></i><i></i><i></i></div></div><span class="illus-lock">${icon("lock")}</span></div>`;
}

function renderPreview() {
  const entry = active();
  const ready = entry?.status === "ready";
  const max = entry?.total || 0;
  $("#preview-toolbar").innerHTML = `<strong>${icon("file")}<span>${esc(entry?.name || "Document preview")}</span></strong>
    ${iconButton("draw", "Draw redaction region", "rect", `aria-pressed="${draw}" ${disabled(!ready || busy())}`)}`;
  const key = ready && page ? pagePath() : `empty:${entry?.status}:${entry?.error}:${workspace.progress}`;
  const canvas = $("#canvas");
  if (key !== canvasKey) {
    canvas.classList.toggle("empty", !(ready && page));
    if (ready && page) {
      canvas.innerHTML = `<div class="paper-frame">
        <img alt="Page ${pageIndex + 1} with current redactions" width="${Math.round(page.size[0])}" height="${Math.round(page.size[1])}">
        <img class="resize-source" alt="" hidden>
        <svg class="regions" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-label="Redaction regions"></svg></div>`;
      canvas.querySelector("img").addEventListener("error", ({ target: image }) => {
        const failed = image.src;
        setTimeout(() => {
          if (canvasKey !== key || !image.isConnected || image.src !== failed) return;
          if (image.dataset.version !== String(workspace.version)) renderPreview();
          else notice("The page preview could not render. Return to the page or retry the document.", true);
        }, 250);
      });
    } else if (!entry) {
      canvas.innerHTML = `<div class="empty-center">${emptyIllustration()}
        <h2>Add PDFs to get started</h2><p>Drop your documents here, or explore the review and export workflow with fictional files.</p>
        <div class="action-row">${button("upload", "Choose PDFs", "upload", "primary", disabled(busy()))}
        ${button("demo", "Try sample PDFs", "file", "secondary", disabled(busy()))}</div></div>`;
    } else {
      const detail = ready ? "Loading local page preview…" : entry.error ||
        (entry.status === "queued" ? "Scan this batch to find sensitive information." :
          entry.status === "processing" ? `${entry.done} of ${entry.total || "?"} pages processed.` :
          "Retry this document to continue.");
      canvas.innerHTML = `<div class="empty-center">${emptyIllustration()}<h2>${esc(statuses[entry.status])}</h2>
        <p>${esc(detail)}</p><div class="action-row">${entry.status === "queued"
          ? button("scan", "Scan documents", "scan", "primary", disabled(busy()))
          : ["failed", "canceled", "locked"].includes(entry.status)
            ? button("retry", entry.status === "locked" ? "Enter password" : "Retry document",
                     entry.status === "locked" ? "lock" : "scan", "primary", disabled(busy())) : ""}</div></div>`;
    }
    canvasKey = key;
  }
  // Keep the page in place while the server renders the latest masked pixels.
  const image = canvas.querySelector(".paper-frame img:not(.resize-source)");
  if (image) {
    const mask = JSON.stringify(page.findings.filter((mark) => mark.decision === "approved").map((mark) => mark.boxes));
    if (image.dataset.mask !== mask || (image.complete && !image.naturalWidth && image.dataset.version !== String(workspace.version))) {
      image.dataset.mask = mask;
      image.dataset.version = workspace.version;
      image.src = `${pagePath()}/image?after=1&v=${workspace.version}`;
    }
  }
  renderRegions();
  const controls = max
    ? `<div class="preview-tools">${iconButton("previous", "Previous page", "left", disabled(pageIndex === 0 || !ready))}
      <span>Page ${pageIndex + 1} of ${max}</span>
      ${iconButton("next", "Next page", "right", disabled(pageIndex + 1 >= max || !ready))}</div>`
    : '<span>Page — of —</span>';
  $("#preview-footer").innerHTML = controls + `<span>${page ? esc(page.method) : "PDF preview"}</span>`;
}

function renderRegions() {
  const svg = $(".regions");
  if (!svg || !page || dragging) return;
  $(".paper-frame").classList.toggle("drawing", draw);
  const bounds = svg.getBoundingClientRect();
  const handleWidth = 8000 / Math.max(bounds.width, 120);
  const handleHeight = 8000 / Math.max(bounds.height, 120);
  const regions = page.findings.filter((mark) => mark.decision === "approved" || !filter || mark.category === filter);
  const handles = [];
  const outlines = regions.sort((left, right) => (left.decision === "approved") - (right.decision === "approved"))
    .flatMap((mark) => mark.boxes.map(([x0, y0, x1, y1], index) => {
      const chosen = mark.id === selected;
      const manual = mark.source === "Manual";
      if (chosen && !draw) {
        for (const [corner, x, y] of [["nw", x0, y0], ["ne", x1, y0], ["sw", x0, y1], ["se", x1, y1]]) {
          handles.push(`<rect class="handle ${corner}" x="${x * 1000 - handleWidth / 2}" y="${y * 1000 - handleHeight / 2}"
            width="${handleWidth}" height="${handleHeight}" data-resize="${mark.id}" data-box="${index}" data-corner="${corner}"/>`);
        }
      }
      return `<rect class="region ${mark.decision} ${chosen ? "selected" : ""} ${manual ? "manual" : ""}"
        x="${x0 * 1000}" y="${y0 * 1000}" width="${(x1 - x0) * 1000}" height="${(y1 - y0) * 1000}"
        data-action="select-mark" data-id="${mark.id}" data-box="${index}"/>`;
    }));
  svg.innerHTML = [...outlines, ...handles].join("");
}

function summarizePage(index, data) {
  const categories = {};
  for (const mark of data.findings) categories[mark.category] = (categories[mark.category] || 0) + 1;
  overview.set(index, { categories, total: data.findings.length,
    pending: data.findings.filter((mark) => mark.decision === "pending").length,
    warnings: data.warnings.length });
}

function overviewRows(entry) {
  return `<section class="page-breakdown" aria-label="Findings by page"><h3>Findings by page</h3>
    <div class="page-breakdown-list">${Array.from({ length: entry.total }, (_, index) => {
      const summary = overview.get(index);
      const categories = summary && Object.entries(summary.categories)
        .map(([key, count]) => `${category(key)} ${count}`).join(" · ");
      return `<button type="button" class="page-summary" data-action="go-page" data-page="${index}"
        aria-current="${index === pageIndex}" ${disabled(busy())}>
        <span><strong>Page ${index + 1}</strong><span>${summary ? `${summary.pending} pending / ${summary.total}` : "Loading…"}</span></span>
        ${categories ? `<small>${esc(categories)}</small>` : ""}
      </button>`;
    }).join("")}</div></section>`;
}

async function loadOverview() {
  const entry = active();
  if (entry?.status !== "ready") return;
  const serial = ++overviewLoad;
  const path = `/api/documents/${entry.id}/pages/`;
  try {
    for (let start = 0; start < entry.total; start += 6) {
      const group = await Promise.all(Array.from({ length: Math.min(6, entry.total - start) },
        (_, offset) => api(path + (start + offset))));
      if (serial !== overviewLoad || docId !== entry.id) return;
      group.forEach((data, offset) => {
        const index = start + offset;
        summarizePage(index, index === pageIndex && page ? page : data);
      });
      if (flow === "review") renderInspector();
    }
  } catch (error) {
    if (serial === overviewLoad) notice(error.message, true);
  }
}

function renderInspector() {
  const entry = active();
  const bottom = `<div class="inspector-bottom"><div class="callout">${icon("shield")}
      <div><strong>Check each page</strong>Automated suggestions can miss sensitive details. Inspect the page and add any missing regions.</div>
      </div></div>`;
  const count = page?.findings.length || 0;
  const heading = `<div class="panel-title"><div><h2>Sensitive information</h2><span class="count">${count}</span></div>
    ${iconButton("settings", "Configure categories and detection rules", "settings")}</div>`;
  if (!entry) {
    $("#inspector").innerHTML = heading + `<div class="inspector-content"><div class="inspector-empty"><span class="badge-icon">${icon("scan")}</span>
      <h3>No findings yet</h3><p>After scanning, suggested redactions will appear here.</p></div></div>` + bottom;
    return;
  }
  const metadata = `<div class="doc-meta">${button("document-options", "Document options", "more", "secondary tiny", disabled(busy()))}</div>`;
  const warnings = page?.warnings.length ? `<details class="warning-list">
    <summary>${page.warnings.length} review ${page.warnings.length === 1 ? "warning" : "warnings"}</summary>
    <ul>${page.warnings.map((warning) => `<li>${esc(warning)}</li>`).join("")}</ul></details>` : "";
  const detailsOpen = $("#inspector details")?.open;
  const oldScroll = $(".findings")?.scrollTop || 0;
  const overviewScroll = $(".page-breakdown-list")?.scrollTop || 0;
  const nameEditor = document.activeElement?.matches("[data-region-name]") ? document.activeElement : null;
  const available = page ? [...new Set(page.findings.map((mark) => mark.category))] : [];
  const filtered = page?.findings.filter((mark) => !filter || mark.category === filter) || [];
  const counts = page ? overviewRows(entry) : "";
  const pending = entry.pending;
  const controls = page ? `<div class="inspector-controls">
      <select id="filter" aria-label="Filter suggestions by category"><option value="">All categories</option>
        ${available.map((key) => `<option value="${key}" ${key === filter ? "selected" : ""}>${esc(category(key))}</option>`).join("")}
      </select><div class="action-row">
      ${button("redact-pdf", "Redact all findings", "", "soft tiny", disabled(!entry.findings || busy()))}
      ${button("keep-pdf", "Keep all pending visible", "", "secondary tiny", disabled(!pending || busy()))}
      ${button("reset-page", "Reset to pending", "", "secondary tiny", disabled(!page.findings.some((mark) => mark.decision !== "pending") || busy()))}
      </div></div>` : "";
  const list = page ? filtered.length ? `<div class="findings">${filtered.map((mark) => {
    const current = mark.id === selected;
    const manual = mark.source === "Manual";
    const name = regionName(mark);
    const title = name || category(mark.category);
    const value = mark.value || (manual ? "" : "Visual finding");
    const target = `data-id="${mark.id}"`;
    return `<article class="finding ${current ? "selected" : ""}" data-finding="${mark.id}" aria-label="${esc(title)}">
      <button type="button" class="finding-summary" data-action="select-mark" ${target} aria-pressed="${current}">
        <span class="finding-head"><strong title="${esc(title)}">${esc(title)}</strong><span class="chip ${mark.decision}">${decisionLabels[mark.decision]}</span></span>
        ${value ? `<span class="finding-value" title="${esc(value)}">${esc(value)}</span>` : ""}
        <small>${esc(mark.source)}${mark.alias ? ` · ${esc(mark.alias)}` : ""}</small>
      </button><div class="finding-actions">
      ${button("redact-mark", "Redact", "", "soft tiny", `${target} ${disabled(busy() || mark.decision === "approved")}`)}
      ${button("keep-mark", "Keep visible", "", "secondary tiny", `${target} ${disabled(busy() || mark.decision === "rejected")}`)}
      ${iconButton("delete-region", mark.boxes.length > 1 ? "Delete all rectangles in this finding" : "Delete region", "trash", `${target} ${disabled(busy())}`)}
      </div>${mark.boxes.map((_, index) => `<div class="rectangle-actions">
        <span>Rectangle ${index + 1}</span>
        ${iconButton("edit-region", `Edit rectangle ${index + 1} coordinates`, "edit", `${target} data-box="${index}" ${disabled(busy())}`)}
        ${mark.boxes.length > 1 ? iconButton("delete-box", `Delete rectangle ${index + 1}`, "trash", `${target} data-box="${index}" ${disabled(busy())}`) : ""}
      </div>`).join("")}${manual ? `<div class="region-name"><label for="name-${mark.id}">Region name</label>
      <input id="name-${mark.id}" data-region-name="${mark.id}" type="text" maxlength="80" autocomplete="off" spellcheck="false"
      placeholder="Manual region" value="${esc(name)}" ${disabled(workspace.busy || uploading)}>
      ${mark.label === undefined ? '<p class="hint">Names in this workspace last until the tab reloads.</p>' : ""}</div>` : ""}</article>`;
  }).join("")}</div>` : '<p class="list-empty">No findings in this view.</p>' : "";
  const review = page ? `<div class="action-row">${button("region", "Add region", "rect", "ghost tiny", disabled(busy()))}
    ${button("review-pdf", entry.reviewed === entry.total ? "PDF reviewed" : "Mark PDF reviewed", "check", "secondary tiny",
        disabled(busy() || entry.reviewed === entry.total))}</div>` : "";
  $("#inspector").innerHTML = heading + `<div class="inspector-content">${counts}${warnings}${controls}${list}${review}${metadata}</div>` + bottom;
  if (detailsOpen && $("#inspector details")) $("#inspector details").open = true;
  if ($(".findings")) $(".findings").scrollTop = oldScroll;
  if ($(".page-breakdown-list")) $(".page-breakdown-list").scrollTop = overviewScroll;
  const replacement = nameEditor && document.getElementById(nameEditor.id);
  if (replacement && !replacement.disabled) {
    replacement.value = nameEditor.value;
    replacement.focus({ preventScroll: true });
    replacement.setSelectionRange(nameEditor.selectionStart, nameEditor.selectionEnd);
  }
}

function renderStatus() {
  const model = workspace.model;
  const alerted = !["ready", "waiting", "loading"].includes(model.status);
  $("#statusbar").innerHTML = `<div><span class="dot ${alerted ? "warn" : ""}"></span>
    <button data-action="model" class="text-button" title="${esc(model.detail || "")}">${esc(modelNames[model.status] || "")}</button>
    ${model.provider ? `<span>· ${esc(model.provider === "CPUExecutionProvider" ? "CPU" : model.provider)}</span>` : ""}
    </div><div>${icon("lock")} <span>Processed on this device</span><span aria-hidden="true">·</span>
    <button data-action="clear" class="text-button" ${disabled(!workspace.documents.length || uploading)}>Clear session</button></div>`;
}

function resetPage() {
  pageLoad += 1;
  overviewLoad += 1;
  overview = new Map();
  page = null;
  draw = false;
  filter = "";
  selected = "";
  canvasKey = "";
}

async function loadPage() {
  if (active()?.status !== "ready") return;
  const serial = ++pageLoad;
  try {
    const data = await api(pagePath());
    if (serial !== pageLoad) return;
    page = data;
    summarizePage(pageIndex, page);
    if (!markById(selected)) selected = "";
    if (!page.findings.some((mark) => mark.category === filter)) filter = "";
    render();
    if (overview.size < active().total) loadOverview();
  } catch (error) {
    if (serial === pageLoad) notice(error.message, true);
  }
}

async function goPage(index) {
  if (busy() || dragging || index === pageIndex || index < 0 || index >= (active()?.total || 0)) return;
  const serial = ++pageLoad;
  const data = await api(`/api/documents/${docId}/pages/${index}`);
  if (serial !== pageLoad) return;
  const canvas = $("#canvas");
  const scroll = [canvas.scrollLeft, canvas.scrollTop];
  const viewport = [window.scrollX, window.scrollY];
  pageIndex = index;
  page = data;
  selected = "";
  selectedBox = 0;
  draw = false;
  if (!page.findings.some((mark) => mark.category === filter)) filter = "";
  summarizePage(index, page);
  renderPreview();
  renderInspector();
  [canvas.scrollLeft, canvas.scrollTop] = scroll;
  window.scrollTo(...viewport);
}

function navigate(which) {
  flow = which;
  render();
}

function renderExport() {
  const docs = workspace.documents;
  const blocked = !docs.length || blocking();
  const pages = docs.reduce((sum, doc) => sum + (doc.total || 0), 0);
  const reviewed = docs.reduce((sum, doc) => sum + doc.reviewed, 0);
  const legacyExport = workspace.downloads.some((file) => file.id === "text");
  const files = workspace.downloads.filter((file) => file.id !== "text" && (!legacyExport || file.id !== "archive"));
  $("#export-workspace").innerHTML = `<section class="panel export-wrap">
    <h2>Redacted PDFs</h2>
    ${blocked ? `<p class="hint">${docs.length ? "Finish processing and review every page before exporting." : "Add PDFs to your workspace."}</p>
      <p class="hint">${reviewed} of ${pages} pages reviewed</p>
      <div class="action-row">${button("review", "Back to review", "left")}</div>`
      : `<label class="field-label" for="dpi">PDF resolution</label>
        <select id="dpi" ${disabled(busy())}>
          ${[100, 150, 200, 300, 400].map((value) => `<option value="${value}" ${value === dpi ? "selected" : ""}>${value} DPI</option>`).join("")}
        </select>
        <p class="hint">Export keeps the page layout as an image. Higher resolutions make larger files.</p>
        <div class="action-row">${button("create-export", "Export redacted PDFs", "download", "primary", disabled(busy()))}
          ${workspace.busy ? button("cancel", "Cancel", "cross") : ""}</div>`}
    </section><aside class="panel export-wrap"><h2>Downloads</h2>
    ${files.length ? files.map((file) => `<div class="download-row">
      <span><strong>${esc(file.name)}</strong><small>${prettyBytes(file.bytes)}</small></span>
      <a class="button secondary tiny" download href="/api/downloads/${file.id}">${icon("download")} Download</a></div>`).join("")
      : `<p class="hint">${workspace.busy && workspace.stage === "export"
        ? `Creating and verifying PDFs (${workspace.progress} / ${workspace.target})…`
        : "Downloads appear here after export."}</p>`}</aside>`;
}

function showDialog(title, body, footer = "") {
  const dialog = $("#dialog");
  dialog.innerHTML = `<header class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2>
    ${iconButton("close-dialog", "Close dialog", "cross")}</header>
    <div class="dialog-content">${body}<p class="dialog-error" id="dialog-error" role="alert"></p></div>
    ${footer ? `<footer class="dialog-bottom">${button("close-dialog", "Cancel", "", "ghost")}${footer}</footer>` : ""}`;
  if (!dialog.open) dialog.showModal();
}

function ask(title, message, action, label, kind = "primary") {
  showDialog(title, `<p>${esc(message)}</p>`, button(action, label, "check", kind));
}

function showSettings() {
  const settings = workspace.settings;
  if (!settings) return;
  const aliases = settings.aliases.map((alias) => [alias.label, alias.kind, ...alias.values].join(" | ")).join("\n");
  const area = (key, text, values) =>
    `<label class="field-label">${text}<textarea id="settings-${key}" spellcheck="false" autocomplete="off">${esc(values.join("\n"))}</textarea></label>`;
  showDialog("Detection settings", `<p>Rules and identity mappings live in this session. Saving settings queues processed documents for a new scan and review.</p>
    <div class="settings-grid">
    <label class="field-label">Detection sensitivity<select id="settings-sensitivity">
      ${[["high", "High · more suggestions"], ["balanced", "Balanced"], ["low", "Low · fewer suggestions"]].map(([value, label]) =>
        `<option value="${value}" ${settings.sensitivity === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
    <label class="field-label">Text extraction<select id="settings-ocr">
      <option value="auto" ${settings.ocr === "auto" ? "selected" : ""}>Prefer PDF text</option>
      <option value="always" ${settings.ocr === "always" ? "selected" : ""}>Force local OCR</option></select></label></div>
    <h3>Sensitive categories</h3><div class="categories">${Object.entries(categories).filter(([key]) => key !== "manual").map(([key, label]) =>
      `<label class="check"><input type="checkbox" name="category" value="${key}" ${settings.enabled.includes(key) ? "checked" : ""}>
      ${esc(label)}</label>`).join("")}</div>
    <div class="settings-grid">${area("phrases", "Custom words and phrases", settings.phrases)}
    ${area("exact", "Exact identifiers", settings.exact)}${area("patterns", "Regular expressions", settings.patterns)}
    ${area("allow", "Allowlisted values", settings.allow)}</div>
    <label class="field-label">Anonymous identity mappings
      <textarea id="settings-aliases" spellcheck="false" autocomplete="off"
        placeholder="Person A | person | Avery Linden | A. Linden">${esc(aliases)}</textarea></label>
    <p>Use one entry per line. Separate the anonymous label, kind and each optional real-name variation with a vertical bar. Kinds are person, employer and institution.</p>`,
  button("save-settings", "Save settings", "check", "primary", disabled(busy())));
}

function showRegion(mark, index) {
  const values = mark.boxes[index];
  showDialog("Edit region coordinates",
    `<p>Coordinates are percentages from the page’s top-left corner.</p>
    <div class="settings-grid">${["Left", "Top", "Right", "Bottom"].map((label, index) =>
      `<label class="field-label">${label} (%)<input id="coord-${index}" type="number" min="0" max="100" step="0.1"
      value="${(values[index] * 100).toFixed(1)}"></label>`).join("")}</div>`,
    button("save-region", "Save region", "check", "primary", `data-id="${mark.id}" data-box="${index}"`));
}

function initialRegion() {
  const paper = $(".paper-frame").getBoundingClientRect();
  const canvas = $("#canvas").getBoundingClientRect();
  const center = (start, end, canvasStart, canvasEnd, screenEnd, halfSize) => {
    const low = Math.max(start, canvasStart, 0);
    const high = Math.min(end, canvasEnd, screenEnd);
    return high > low ? clamp(((low + high) / 2 - start) / (end - start), halfSize, 1 - halfSize) : .5;
  };
  const halfWidth = .12;
  const halfHeight = .035;
  const x = center(paper.left, paper.right, canvas.left, canvas.right, window.innerWidth, halfWidth);
  const y = center(paper.top, paper.bottom, canvas.top, canvas.bottom, window.innerHeight, halfHeight);
  return [x - halfWidth, y - halfHeight, x + halfWidth, y + halfHeight];
}

async function uploadFiles(files) {
  if (!files.length || busy()) return;
  uploading = true;
  render();
  const failures = [];
  try {
    for (const file of files) {
      try {
        await api("/api/upload", { method: "POST", body: file,
          headers: { "X-Hushkoi-Filename": encodeURIComponent(file.name), "Content-Type": "application/pdf" } });
      } catch (error) {
        failures.push(`${file.name}: ${error.message}`);
      }
    }
    updateState(await api("/api/state"));
    notice(failures.length ? failures.join(" · ") : `${files.length} ${files.length === 1 ? "PDF" : "PDFs"} queued for scanning.`, Boolean(failures.length));
  } finally {
    uploading = false;
    render();
  }
}

async function saveMark(id, body) {
  const path = pagePath();
  const mark = await api(`${path}/findings/${id}`, { method: "PATCH", body });
  const next = await api("/api/state");
  if (page && pagePath() === path) {
    if (id === "manual") page.findings.push(mark);
    else if (mark) page.findings = page.findings.map((current) => current.id === mark.id
      ? { ...current, boxes: mark.boxes, decision: mark.decision } : current);
    else page.findings = page.findings.filter((current) => current.id !== id);
    if (mark && (body.box || body.boxes)) selected = mark.id;
    page.reviewed = false;
    summarizePage(pageIndex, page);
  }
  updateState(next);
  return mark;
}

async function editRectangle(mark, index, box) {
  if (box && (box.some((value) => !Number.isFinite(value) || value < 0 || value > 1)
      || box[2] - box[0] < .002 || box[3] - box[1] < .002)) {
    throw new Error("Keep the rectangle inside the page and give it a width and height of at least 0.2%.");
  }
  if (box && mark.source === "Manual" && mark.boxes.length === 1) return saveMark(mark.id, { box });
  const boxes = mark.boxes.slice();
  if (box) boxes[index] = box;
  else boxes.splice(index, 1);
  try {
    return await saveMark(mark.id, { boxes, previous_boxes: mark.boxes });
  } catch (error) {
    if (error.message === "Some fields contain unsupported or invalid values.") throw olderRectangleServer();
    throw error;
  }
}

function olderRectangleServer() {
  return new Error(`This workspace is on port ${location.port} and its server doesn't support editing suggested rectangles. Open the workspace running the updated server to edit them.`);
}

async function renameRegion(input) {
  const id = input.dataset.regionName;
  const mark = markById(id);
  if (!mark) return;
  const label = input.value.trim();
  if (label === regionName(mark)) {
    input.value = label;
    return;
  }
  if (mark.label === undefined) tabRegionNames.set(id, { document: docId, name: label });
  else {
    const saved = await api(`${pagePath()}/findings/${id}`, { method: "PATCH", body: { label } });
    if (!markById(id)) return;
    markById(id).label = saved.label;
  }
  const card = $(`[data-finding="${id}"]`);
  if (!card) return;
  const title = label || category(mark.category);
  const heading = card.querySelector(".finding-head strong");
  heading.textContent = title;
  heading.title = title;
  card.setAttribute("aria-label", title);
  if (input.value.trim() === label) input.value = label;
}

async function decideScope(decision, currentPage = false) {
  const body = { decision, pending_only: decision === "rejected", document: docId };
  if (currentPage) body.page = pageIndex;
  updateState(await api("/api/decisions", { method: "POST", body }));
  await loadPage();
  if (!currentPage) await loadOverview();
}

async function doAction(action, target) {
  const entry = active();
  const close = () => $("#dialog").close();
  const send = async (path, method = "POST", body) => updateState(await api(path, { method, body }));
  switch (action) {
    case "upload": if (!busy()) $("#files").click(); break;
    case "dismiss": notice(""); break;
    case "theme": setTheme(theme === "dark" ? "light" : "dark"); break;
    case "review": case "export": await navigate(action); break;
    case "settings": showSettings(); break;
    case "close-dialog": close(); break;
    case "model": showDialog("Local model status", `<p>${esc(workspace.model.detail || "")}</p>
      ${workspace.model.peak_mb ? `<p>Worker peak memory observed: ${workspace.model.peak_mb} MiB.</p>` : ""}
      ${workspace.model.native_network_guard ? "<p>The macOS worker profile blocks network sockets.</p>" : ""}
      <p>The setup script downloads and verifies the pinned OpenAI Privacy Filter files. The workspace loads them locally on first scan.</p>`); break;
    case "clear": ask("Clear this session?", "This removes uploaded copies, local identity mappings, reviews and temporary exports from this workspace.",
                        "clear-confirmed", "Clear session", "danger"); break;
    case "clear-confirmed":
      await api("/api/session", { method: "DELETE" });
      close(); resetPage(); docId = ""; flow = "review";
      tabRegionNames.clear();
      await bootstrap(); notice("Session cleared."); break;
    case "demo":
      notice("");
      await api("/api/demo", { method: "POST" });
      updateState(await api("/api/state")); break;
    case "scan": notice(""); await send("/api/scan"); break;
    case "cancel": await send("/api/cancel"); if (workspace.message) notice(workspace.message); break;
    case "draw":
      draw = !draw; selected = "";
      renderPreview(); renderInspector();
      if (draw) notice("Drag on the page to cover a sensitive region. Use Add region for keyboard entry.");
      else notice("");
      break;
    case "select-document":
      if (docId !== target.dataset.id) {
        docId = target.dataset.id; pageIndex = 0; resetPage(); render(); await loadPage();
      }
      break;
    case "previous": case "next":
      await goPage(pageIndex + (action === "previous" ? -1 : 1)); break;
    case "go-page": await goPage(Number(target.dataset.page)); break;
    case "select-mark":
      selected = target.dataset.id;
      selectedBox = Number(target.dataset.box || 0);
      renderRegions(); renderInspector();
      if (target.tagName.toLowerCase() === "rect") $(".finding.selected")?.scrollIntoView({ block: "nearest" });
      else $(".finding.selected .finding-summary")?.focus({ preventScroll: true });
      break;
    case "redact-mark": case "keep-mark":
      await saveMark(target.dataset.id, { decision: action === "redact-mark" ? "approved" : "rejected" }); break;
    case "reset-page": await decideScope("pending", true); break;
    case "redact-pdf": await decideScope("approved"); break;
    case "keep-pdf": ask("Keep pending findings in this PDF visible?",
        "The corresponding source information can appear in the export.",
        "keep-pdf-confirmed", "Keep all pending visible", "danger"); break;
    case "keep-pdf-confirmed": await decideScope("rejected"); close(); break;
    case "region": {
      const box = initialRegion();
      draw = false;
      if (filter !== "manual") filter = "";
      selectedBox = 0;
      const mark = await saveMark("manual", { box, decision: "pending" });
      if (selected === mark.id && flow === "review") {
        const list = $(".findings");
        const finding = $(".finding.selected");
        if (list && finding) list.scrollTop += finding.getBoundingClientRect().top - list.getBoundingClientRect().top;
        $(".regions .handle")?.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
      break;
    }
    case "edit-region": showRegion(markById(target.dataset.id), Number(target.dataset.box)); break;
    case "save-region": {
      const box = [0, 1, 2, 3].map((index) => $(`#coord-${index}`).valueAsNumber / 100);
      if (box.some((num) => !Number.isFinite(num))) throw new Error("Enter four valid coordinates.");
      await editRectangle(markById(target.dataset.id), Number(target.dataset.box), box); close(); break;
    }
    case "delete-box": {
      const mark = markById(target.dataset.id);
      const index = Number(target.dataset.box);
      selectedBox = Math.min(index, mark.boxes.length - 2);
      await editRectangle(mark, index, null); break;
    }
    case "delete-region": {
      const id = target.dataset.id;
      const path = pagePath();
      const mark = markById(id);
      try {
        await api(`${path}/findings/${id}`, { method: "DELETE" });
      } catch (error) {
        if (mark?.source !== "Manual" && error.message === "Manual region not found.") throw olderRectangleServer();
        throw error;
      }
      tabRegionNames.delete(id);
      const next = await api("/api/state");
      if (page && pagePath() === path) {
        page.findings = page.findings.filter((mark) => mark.id !== id);
        page.reviewed = false;
        summarizePage(pageIndex, page);
        if (selected === id) selected = "";
      }
      updateState(next);
      break;
    }
    case "review-pdf":
      if (entry.pending) throw new Error("Choose Redact or Keep visible for all pending findings in this PDF first.");
      ask("Mark this PDF reviewed?",
        `Confirm that you inspected all ${entry.total} pages and checked any warnings. ${entry.warnings} pages have warnings.`,
        "review-pdf-confirmed", "Mark PDF reviewed");
      break;
    case "review-pdf-confirmed": {
      const path = `/api/documents/${docId}/pages/`;
      for (let index = 0; index < entry.total; index += 1) {
        await api(`${path}${index}/review`, { method: "POST", body: { acknowledge: true } });
      }
      close(); updateState(await api("/api/state")); await loadPage();
      break;
    }
    case "document-options":
      showDialog("Document options",
        `<p>Detected type: ${esc(entry.kind)}. Move the document within the export order.</p>
        <div class="action-row">${button("move-up", "Move up", "up")}${button("move-down", "Move down", "down")}
        ${button("remove-document", "Remove", "trash", "danger")}</div>`);
      break;
    case "move-up": case "move-down":
      await send(`/api/documents/${docId}`, "PATCH", { direction: action === "move-up" ? "up" : "down" });
      close(); break;
    case "remove-document": {
      const removal = workspace.documents.find((doc) => doc.id === (target.dataset.id || docId));
      if (!removal || busy()) break;
      showDialog("Remove PDF?", `<p>Remove <strong>${esc(removal.name)}</strong> and its review data from this batch?</p>`,
        button("confirm-remove-document", "Remove PDF", "trash", "danger", `data-id="${removal.id}"`));
      break;
    }
    case "confirm-remove-document":
      await send(`/api/documents/${target.dataset.id}`, "DELETE");
      for (const [id, record] of tabRegionNames) {
        if (record.document === target.dataset.id) tabRegionNames.delete(id);
      }
      close(); notice("PDF removed from the batch."); break;
    case "retry":
      if (entry.status === "locked") {
        showDialog("Unlock PDF", '<label class="field-label">PDF password<input id="pdf-password" type="password" autocomplete="off"></label>',
          button("retry-unlock", "Unlock and scan", "lock", "primary"));
      } else { notice(""); await send(`/api/documents/${docId}/retry`, "POST", {}); }
      break;
    case "retry-unlock":
      notice(""); await send(`/api/documents/${docId}/retry`, "POST", { password: $("#pdf-password").value }); close(); break;
    case "save-settings": {
      const entries = (key) => $(`#settings-${key}`).value.split(/\n/).map((line) => line.trim()).filter(Boolean);
      const settings = {
        sensitivity: $("#settings-sensitivity").value, ocr: $("#settings-ocr").value,
        enabled: [...document.querySelectorAll('input[name="category"]:checked')].map((input) => input.value),
        aliases: entries("aliases").map((line) => {
          const [label, kind, ...values] = line.split("|").map((value) => value.trim());
          return { label, kind, values: values.filter(Boolean) };
        }),
      };
      for (const key of ["exact", "phrases", "patterns", "allow"]) settings[key] = entries(key);
      await send("/api/settings", "PUT", settings);
      close(); notice("Detection settings saved. Scan queued documents to apply them."); break;
    }
    case "create-export":
      notice(""); await send("/api/export", "POST", { mode: "pdf", dpi, acknowledge: true }); break;
  }
}

const quick = new Set(["upload", "dismiss", "theme", "draw", "select-mark", "select-document",
  "previous", "next", "go-page", "close-dialog", "settings", "model", "edit-region", "review", "export",
  "document-options", "remove-document", "clear", "retry"]);
document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-action]");
  if (!target || target.disabled) return;
  const action = target.dataset.action;
  if (acting && !quick.has(action)) return;
  const lock = !quick.has(action) && action !== "cancel";
  if (lock) acting = true;
  try {
    await doAction(action, target);
  } catch (error) {
    if ($("#dialog").open && $("#dialog-error")) $("#dialog-error").textContent = error.message;
    else notice(error.message, true);
  } finally {
    if (lock) {
      acting = false;
      render();
    }
  }
});

document.addEventListener("change", async (event) => {
  const input = event.target;
  try {
    if (input.dataset.regionName) {
      await renameRegion(input);
    } else if (input.id === "filter") {
      filter = input.value;
      renderRegions(); renderInspector(); $("#filter").focus();
    } else if (input.id === "dpi") {
      dpi = Number(input.value);
    }
  } catch (error) {
    notice(error.message, true); render();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Delete" || event.key === "Backspace") {
    if (flow !== "review" || busy() || dragging || $("#dialog").open ||
        event.target.closest("input, textarea, select, [contenteditable]")) return;
    const mark = markById(selected);
    if (!mark?.boxes[selectedBox]) return;
    const action = mark.boxes.length > 1 ? `[data-action="delete-box"][data-box="${selectedBox}"]` : '[data-action="delete-region"]';
    const control = $(`[data-finding="${mark.id}"] ${action}`);
    if (control) {
      event.preventDefault();
      control.click();
    }
    return;
  }
  if (event.target.dataset.regionName && event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    event.target.blur();
  }
});

$("#dialog").addEventListener("close", () => { $("#dialog").replaceChildren(); });

$("#files").addEventListener("change", (event) => {
  const files = [...event.target.files];
  event.target.value = "";
  uploadFiles(files).catch((error) => notice(error.message, true));
});
$("#drop").addEventListener("click", () => { if (!busy()) $("#files").click(); });
$("#drop").addEventListener("keydown", (event) => {
  if ([" ", "Enter"].includes(event.key)) {
    event.preventDefault();
    if (!busy()) $("#files").click();
  }
});
for (const target of [$("#drop"), $("#canvas")]) {
  target.addEventListener("dragover", (event) => {
    if (event.dataTransfer.types.includes("Files")) {
      event.preventDefault(); $("#drop").classList.add("drag");
    }
  });
  target.addEventListener("dragleave", () => $("#drop").classList.remove("drag"));
  target.addEventListener("drop", (event) => {
    event.preventDefault(); $("#drop").classList.remove("drag");
    uploadFiles([...event.dataTransfer.files]).catch((error) => notice(error.message, true));
  });
}
window.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
window.addEventListener("drop", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });

const point = (event, svg) => {
  const bounds = svg.getBoundingClientRect();
  return [(event.clientX - bounds.left) / bounds.width, (event.clientY - bounds.top) / bounds.height];
};
const clamp = (value, low = 0, high = 1) => Math.max(low, Math.min(high, value));

document.addEventListener("pointerdown", (event) => {
  if (!selected || dragging || event.button !== 0 || event.target.closest(".regions [data-id], .regions [data-resize]")) return;
  selected = "";
  selectedBox = 0;
  const finding = $(".finding.selected");
  finding?.classList.remove("selected");
  finding?.querySelector(".finding-summary").setAttribute("aria-pressed", "false");
  renderRegions();
}, { capture: true });

$("#canvas").addEventListener("pointerdown", (event) => {
  const svg = $(".regions");
  if (!svg || busy() || event.button !== 0 || !event.target.closest(".paper-frame")) return;
  const id = event.target.dataset.resize || event.target.dataset.id;
  const mark = markById(id);
  const index = Number(event.target.dataset.box);
  const kind = draw ? "new" : event.target.dataset.resize ? "resize" : "move";
  if (!draw && !mark?.boxes[index]) return;
  const start = point(event, svg);
  const box = mark?.boxes[index];
  dragging = { start, kind, box, mark, index, id, corner: event.target.dataset.corner, moved: false, next: null };
  if (kind !== "new" && box) {
    const region = svg.querySelector(`.region[data-id="${id}"][data-box="${index}"]`);
    region?.classList.add("editing");
    if (mark.decision === "approved") {
      const [left, top, right, bottom] = box;
      const image = $(".resize-source");
      image.style.clipPath = `inset(${Math.max(0, top * 100 - .2)}% ${Math.max(0, (1 - right) * 100 - .2)}% ${Math.max(0, (1 - bottom) * 100 - .2)}% ${Math.max(0, left * 100 - .2)}%)`;
      const src = `${pagePath()}/image?after=0`;
      if (image.getAttribute("src") !== src) image.src = src;
      image.hidden = false;
    }
  }
  svg.setPointerCapture(event.pointerId);
  const visual = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  visual.setAttribute("class", "region draft");
  svg.append(visual);
  dragging.visual = visual;
  if (draw) event.preventDefault();
});

$("#canvas").addEventListener("pointermove", (event) => {
  if (!dragging) return;
  const [x, y] = point(event, $(".regions"));
  const [sx, sy] = dragging.start;
  if (Math.abs(x - sx) + Math.abs(y - sy) > .004) dragging.moved = true;
  let [a, b, c, d] = dragging.box || [sx, sy, sx, sy];
  if (dragging.kind === "new") {
    [a, b, c, d] = [Math.min(x, sx), Math.min(y, sy), Math.max(x, sx), Math.max(y, sy)].map((n) => clamp(n));
  } else if (dragging.kind === "resize") {
    const dx = x - sx;
    const dy = y - sy;
    if (dragging.corner.endsWith("w")) a = clamp(a + dx, 0, Math.max(0, c - .003));
    else c = clamp(c + dx, Math.min(1, a + .003));
    if (dragging.corner.startsWith("n")) b = clamp(b + dy, 0, Math.max(0, d - .003));
    else d = clamp(d + dy, Math.min(1, b + .003));
  } else {
    const dx = clamp(x - sx, -a, 1 - c), dy = clamp(y - sy, -b, 1 - d);
    a += dx; b += dy; c += dx; d += dy;
  }
  dragging.next = [a, b, c, d];
  const attributes = { x: a, y: b, width: c - a, height: d - b };
  for (const [key, value] of Object.entries(attributes)) dragging.visual.setAttribute(key, value * 1000);
});

$("#canvas").addEventListener("pointerup", async () => {
  if (!dragging) return;
  const item = dragging;
  dragging = null;
  item.visual.remove();
  $(".resize-source").hidden = true;
  if (!item.moved || !item.next) {
    if (item.id && item.kind !== "new") { selected = item.id; selectedBox = item.index; renderRegions(); renderInspector(); }
    return;
  }
  if (item.kind === "new") draw = false;
  try {
    if (item.kind === "new") { selectedBox = 0; await saveMark("manual", { box: item.next, decision: "pending" }); }
    else { selectedBox = item.index; await editRectangle(item.mark, item.index, item.next); }
  }
  catch (error) { notice(error.message, true); render(); }
});
$("#canvas").addEventListener("pointercancel", () => {
  if (dragging) { dragging.visual.remove(); dragging = null; $(".resize-source").hidden = true; renderRegions(); }
});

async function bootstrap() {
  const response = await api("/api/session");
  ({ csrf, categories } = response);
  delete response.csrf;
  delete response.categories;
  updateState(response);
}

setTheme(window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
$("#settings").innerHTML = icon("settings");
$("#settings").title = "Detection settings";
render();
bootstrap().catch((error) => notice(error.message, true));
