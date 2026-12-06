const file = document.querySelector("#file");
const zone = document.querySelector("#drop-zone");
const fileLabel = document.querySelector("#file-label");
const form = document.querySelector("#upload-form");
const submit = document.querySelector("#submit");
const mappingForm = document.querySelector("#column-mapping");
const mappingFields = [...mappingForm.querySelectorAll("select")];
const mappingStatus = document.querySelector("#mapping-status");
const sample = document.querySelector("#sample");
const download = document.querySelector("#download");
const downloadLabel = document.querySelector("#download-label");
const rows = document.querySelector("#rows");
const count = document.querySelector("#row-count");
const message = document.querySelector("#message");
const result = document.querySelector(".result");
const resultPanels = result.querySelectorAll(".metrics, .table-panel");
const batch = document.querySelector("#batch-name");
const filters = [...document.querySelectorAll("[data-filter]")];
const pager = document.querySelector("#pager");
const previous = document.querySelector("#previous");
const next = document.querySelector("#next");
const pageNumber = document.querySelector("#page-number");

const pageSize = 25;
const labels = { ready: "Ready", review: "Needs review", duplicate: "Duplicate" };
const exportScopes = { all: "all", ready: "ready", review: "needs review", duplicate: "duplicates" };
let report;
let selectedFile;
let suggestedColumns;
let inspecting;
let filter = "all";
let page = 1;
let pending;

function showMappingStatus(text, error = false) {
  mappingStatus.hidden = !text;
  mappingStatus.textContent = text;
  mappingStatus.classList.toggle("error", error);
}

function updateSubmit() {
  const selections = mappingFields.map(field => field.value);
  const complete = !mappingForm.hidden && selections.every(Boolean);
  const repeated = complete && new Set(selections).size !== selections.length;
  submit.disabled = !selectedFile || !!pending || !complete || repeated;
  if (!mappingForm.hidden) {
    showMappingStatus(repeated ? "Choose a different column for each field." : "", repeated);
  }
}

async function selectFile(value) {
  inspecting?.abort();
  selectedFile = value;
  suggestedColumns = undefined;
  mappingForm.hidden = true;
  fileLabel.textContent = value?.name ?? "Choose or drop a CSV";
  showMappingStatus(value ? "Reading column names…" : "");
  updateSubmit();
  if (!value) return;

  const controller = new AbortController();
  inspecting = controller;
  try {
    if (value.size > 512 * 1024) throw new Error("Choose a CSV file under 512 KB.");
    const response = await fetch("/api/columns", { method: "POST", body: value, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (controller.signal.aborted) return;
    if (!response.ok || !data) throw new Error(data?.detail || "Couldn’t read the columns. Choose the file again.");
    suggestedColumns = data.suggested;
    const names = new Set();
    const duplicateNames = new Set();
    for (const name of data.columns.map(name => name.trim())) {
      if (names.has(name)) duplicateNames.add(name);
      names.add(name);
    }
    for (const field of mappingFields) {
      field.replaceChildren(new Option("Choose a column", ""));
      data.columns.forEach((name, index) => {
        const label = name.trim();
        const option = label && !duplicateNames.has(label) ? label : `${label || "Unnamed"} (column ${index + 1})`;
        field.add(new Option(option, index));
      });
      field.value = suggestedColumns[field.dataset.field] ?? "";
    }
    mappingForm.hidden = false;
    updateSubmit();
  } catch (error) {
    if (!controller.signal.aborted) showMappingStatus(error.message, true);
  }
}

file.addEventListener("change", () => selectFile(file.files[0]));
mappingForm.addEventListener("change", updateSubmit);
zone.addEventListener("dragover", event => {
  event.preventDefault();
  zone.classList.add("dragging");
});
zone.addEventListener("dragleave", () => zone.classList.remove("dragging"));
zone.addEventListener("drop", event => {
  event.preventDefault();
  zone.classList.remove("dragging");
  const droppedFile = event.dataTransfer.files[0];
  if (droppedFile) {
    file.value = "";
    selectFile(droppedFile);
  }
});

function renderRows() {
  const matching = (report?.rows ?? []).filter(row => filter === "all" || row.status === filter);
  const pages = Math.max(1, Math.ceil(matching.length / pageSize));
  const start = (page - 1) * pageSize;
  count.textContent = matching.length ? `${start + 1}–${Math.min(start + pageSize, matching.length)} of ${matching.length} rows` : "0 rows";
  rows.replaceChildren();
  for (const row of matching.slice(start, start + pageSize)) {
    const tr = rows.insertRow();
    tr.setAttribute("role", "row");
    for (const value of [row.row, row.record_id, row.team, row.occurred_on, row.duration_minutes]) {
      tr.insertCell().textContent = value === "" || value == null ? "—" : value;
    }
    tr.cells[1].className = "record-id";
    const badge = document.createElement("span");
    badge.className = `badge ${row.status}`;
    badge.textContent = labels[row.status];
    const status = tr.insertCell();
    status.className = "record-status";
    status.append(badge);
    const issues = tr.insertCell();
    issues.className = row.issues.length ? "record-issues" : "record-issues no-issues";
    issues.textContent = row.issues.join(" ") || "—";
    const details = tr.insertCell();
    details.className = "mobile-details";
    details.textContent = [row.team, row.occurred_on,
      row.duration_minutes == null ? "" : `${row.duration_minutes} min`, `Row ${row.row}`].filter(Boolean).join(" · ");
  }
  if (!matching.length) {
    const tr = rows.insertRow();
    tr.setAttribute("role", "row");
    const cell = tr.insertCell();
    cell.colSpan = 7;
    cell.textContent = report ? "No records match this filter." : "Upload a CSV or try the sample.";
  }
  pager.hidden = pages === 1;
  previous.disabled = page === 1;
  next.disabled = page === pages;
  pageNumber.textContent = `Page ${page} of ${pages}`;
}

function showMessage(text, error = false) {
  message.hidden = !text;
  message.textContent = text ?? "";
  message.classList.toggle("error", error);
}

function csvForFilter() {
  return filter === "ready" ? report?.clean_csv : report?.exports?.[filter];
}

function filterRows(status) {
  filter = status;
  page = 1;
  for (const option of filters) {
    option.setAttribute("aria-pressed", String(option.dataset.filter === status));
  }
  const exportCount = status === "all" ? report.total : report.counts[status];
  downloadLabel.textContent = `Export ${exportScopes[status]} (${exportCount.toLocaleString()})`;
  download.disabled = !exportCount || !csvForFilter();
  renderRows();
}

for (const option of filters) {
  option.addEventListener("click", () => filterRows(option.dataset.filter));
}
previous.addEventListener("click", () => { page -= 1; renderRows(); });
next.addEventListener("click", () => { page += 1; renderRows(); });

async function loadReport(source, mapping) {
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  report = null;
  batch.textContent = source?.name ?? "Sample operations log";
  for (const panel of resultPanels) panel.hidden = true;
  download.disabled = true;
  downloadLabel.textContent = "Export CSV";
  submit.disabled = true;
  result.setAttribute("aria-busy", "true");
  showMessage(source ? "Reviewing CSV…" : "Loading sample…");
  try {
    if (source?.size > 512 * 1024) throw new Error("Choose a CSV file under 512 KB.");
    const response = await fetch(source ? "/api/review" : "/api/sample", {
      method: source ? "POST" : "GET",
      body: source,
      headers: mapping ? { "X-Column-Mapping": mapping.join(",") } : undefined,
      signal: controller.signal,
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.detail || "The review couldn’t finish. Try again.");
    if (controller.signal.aborted) return;
    report = data;
    for (const [name, value] of Object.entries({ total: report.total, ...report.counts })) {
      document.getElementById(name).textContent = value.toLocaleString();
    }
    filterRows("all");
    for (const panel of resultPanels) panel.hidden = false;
    showMessage(report.storage === "unavailable" ? "Review complete. The cloud summary could not be saved." : "");
  } catch (error) {
    if (!controller.signal.aborted) {
      const detail = error instanceof Error ? error.message : "The review couldn’t finish.";
      showMessage(`${source ? "File not reviewed." : "Sample unavailable."} ${detail}`, true);
    }
  } finally {
    if (pending === controller) {
      pending = null;
      result.setAttribute("aria-busy", "false");
      updateSubmit();
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  if (submit.disabled) return;
  const mapping = mappingFields.map(field => Number(field.value));
  const changed = mappingFields.some((field, index) => mapping[index] !== suggestedColumns[field.dataset.field]);
  loadReport(selectedFile, changed ? mapping : undefined);
});
sample.addEventListener("click", () => loadReport());
download.addEventListener("click", () => {
  const csv = csvForFilter();
  if (download.disabled || !csv) return;
  const address = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = address;
  link.download = `ops-${exportScopes[filter].replace(" ", "-")}-rows.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 1000);
});

loadReport();
