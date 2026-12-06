const file = document.querySelector("#file");
const zone = document.querySelector("#drop-zone");
const fileLabel = document.querySelector("#file-label");
const form = document.querySelector("#upload-form");
const submit = document.querySelector("#submit");
const rulesPanel = document.querySelector("#column-rules");
const addRule = document.querySelector("#add-rule");
const rulesDialog = document.querySelector("#rules-dialog");
const rulesEditor = document.querySelector("#rules-editor");
const mobileRules = window.matchMedia("(max-width: 730px)");
document.querySelector("#open-rules").addEventListener("click", () => {
  if (!mobileRules.matches) return;
  document.querySelector("#rules-dialog-content").append(rulesEditor);
  rulesDialog.showModal();
  document.body.classList.add("rules-open");
});
for (const id of ["close-rules", "done-rules"]) {
  document.getElementById(id).addEventListener("click", () => rulesDialog.close());
}
rulesDialog.addEventListener("close", () => {
  document.querySelector("#rules-home").append(rulesEditor);
  document.body.classList.remove("rules-open");
});
mobileRules.addEventListener("change", () => {
  if (!mobileRules.matches && rulesDialog.open) rulesDialog.close();
});
const sheetField = document.querySelector("#sheet-field");
const sheetSelect = document.querySelector("#sheet");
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
let columns = [];
let sheetIndex = 0;
let inspecting;
let filter = "all";
let page = 1;
let pending;

function showMappingStatus(text, error = false) {
  mappingStatus.hidden = !text;
  mappingStatus.textContent = text;
  mappingStatus.classList.toggle("error", error);
}

const ruleTypes = { text: "Text", id: "ID", date: "Date (YYYY-MM-DD)", integer: "Whole number ≥ 0", number: "Number", email: "Email" };
const defaults = { record_id: "id", occurred_on: "date", team: "text", duration_minutes: "integer" };

function addColumnRule(name = "", kind = "text", required = true, unique = false) {
  const item = document.createElement("fieldset");
  item.className = "column-rule";
  const legend = document.createElement("legend");
  legend.textContent = "Column rule";
  item.append(legend);
  for (const [label, control] of [["Header name", document.createElement("input")], ["Check", document.createElement("select")]]) {
    const wrapper = document.createElement("label");
    wrapper.textContent = label;
    if (control.tagName === "INPUT") {
      control.value = name;
      control.maxLength = 150;
      control.placeholder = "e.g. customer_id";
      control.setAttribute("list", "file-headers");
      control.className = "rule-name";
    } else {
      for (const [value, text] of Object.entries(ruleTypes)) control.add(new Option(text, value));
      control.value = kind;
      control.className = "rule-type";
    }
    wrapper.append(control);
    item.append(wrapper);
  }
  const checks = document.createElement("div");
  checks.className = "rule-checks";
  for (const [label, key, checked] of [["Required", "required", required], ["Unique", "unique", unique]]) {
    const wrapper = document.createElement("label");
    const control = document.createElement("input");
    control.type = "checkbox";
    control.className = `rule-${key}`;
    control.checked = checked;
    wrapper.append(control, label);
    checks.append(wrapper);
  }
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "text-button";
  remove.textContent = "Remove";
  remove.setAttribute("aria-label", "Remove column rule");
  remove.addEventListener("click", () => { item.remove(); updateSubmit(); });
  checks.append(remove);
  item.append(checks);
  rulesPanel.append(item);
  updateSubmit();
}

function currentRules() {
  return [...rulesPanel.querySelectorAll(".column-rule")].map(item => ({
    name: item.querySelector(".rule-name").value.trim(), type: item.querySelector(".rule-type").value,
    required: item.querySelector(".rule-required").checked, unique: item.querySelector(".rule-unique").checked,
  }));
}

function updateSubmit() {
  const rules = currentRules();
  const names = rules.map(rule => rule.name.toLowerCase());
  const available = columns.map(name => name.trim().toLowerCase());
  const invalid = !rules.length || names.some(name => !available.includes(name)) || new Set(names).size !== names.length;
  submit.disabled = !selectedFile || !!pending || !!inspecting || invalid;
  addRule.disabled = rules.length >= 50;
  document.querySelector("#rule-count").textContent = `(${rules.length})`;
  if (selectedFile && !inspecting) showMappingStatus(invalid ? "Each rule needs a different header name from your file." : "");
}

async function selectFile(value, sheet = 0) {
  inspecting?.abort();
  pending?.abort();
  pending = undefined;
  result.setAttribute("aria-busy", "false");
  selectedFile = value;
  sheetIndex = sheet;
  columns = [];
  fileLabel.textContent = value?.name ?? "Choose CSV or Excel";
  const controller = new AbortController();
  inspecting = controller;
  showMappingStatus(value ? "Reading your spreadsheet…" : "");
  updateSubmit();
  if (!value) { inspecting = undefined; return; }
  try {
    if (value.size > 512 * 1024) throw new Error("Choose a file under 512 KB.");
    const format = value.name.toLowerCase().split(".").pop();
    if (!["csv", "xlsx"].includes(format)) throw new Error("Choose CSV or Excel .xlsx. Save older .xls files as .xlsx first.");
    const response = await fetch(`/api/inspect?format=${format}&sheet=${sheet}`, { method: "POST", body: value, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (controller.signal.aborted) return;
    if (!response.ok || !data) throw new Error(data?.detail || "Couldn’t read this spreadsheet. Try saving it again.");
    columns = data.columns;
    sheetField.hidden = !data.sheets.length;
    sheetSelect.replaceChildren(...data.sheets.map((name, index) => new Option(name, index)));
    sheetSelect.value = sheet;
    let suggestions = document.querySelector("#file-headers");
    if (!suggestions) { suggestions = document.createElement("datalist"); suggestions.id = "file-headers"; form.append(suggestions); }
    suggestions.replaceChildren(...columns.map(name => new Option(name)));
    const existing = currentRules();
    rulesPanel.replaceChildren();
    const configured = columns.map(name => existing.find(rule => rule.name.toLowerCase() === name.trim().toLowerCase()) ||
      { name, type: defaults[name.trim().toLowerCase()] || "text", required: true, unique: name.trim().toLowerCase() === "record_id" });
    for (const rule of configured) addColumnRule(rule.name, rule.type, rule.required, rule.unique);
  } catch (error) {
    if (!controller.signal.aborted) showMappingStatus(error.message, true);
  } finally {
    if (inspecting === controller) { inspecting = undefined; if (columns.length) updateSubmit(); }
  }
}

file.addEventListener("change", () => selectFile(file.files[0]));
sheetSelect.addEventListener("change", () => selectFile(selectedFile, Number(sheetSelect.value)));
rulesPanel.addEventListener("input", updateSubmit);
addRule.addEventListener("click", () => addColumnRule());
for (const [name, type] of Object.entries(defaults)) addColumnRule(name, type, true, name === "record_id");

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
    tr.insertCell().textContent = row.row;
    report.columns.forEach((name, index) => {
      const cell = tr.insertCell();
      cell.className = "data-cell";
      cell.dataset.label = name;
      cell.textContent = row.cells[index] || "—";
    });
    const badge = document.createElement("span");
    badge.className = `badge ${row.status}`;
    badge.textContent = labels[row.status];
    const status = tr.insertCell();
    status.className = "record-status";
    status.append(badge);
    const issues = tr.insertCell();
    issues.className = row.issues.length ? "record-issues" : "record-issues no-issues";
    issues.textContent = row.issues.join(" ") || "—";

  }
  if (!matching.length) {
    const tr = rows.insertRow();
    tr.setAttribute("role", "row");
    const cell = tr.insertCell();
    cell.colSpan = (report?.columns.length || 0) + 3;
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

async function loadReport(source) {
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
    if (source?.size > 512 * 1024) throw new Error("Choose a file under 512 KB.");
    const format = source?.name.toLowerCase().split(".").pop() || "csv";
    const response = await fetch(`/api/validate?format=${format}&sheet=${source ? sheetIndex : 0}`, {
      method: "POST",
      body: source || await (await fetch("/api/sample.csv")).blob(),
      headers: { "X-Validation-Rules": encodeURIComponent(JSON.stringify(source ? currentRules() : Object.entries(defaults).map(([name, type]) => ({name, type, required: true, unique: name === "record_id"})))) },
      signal: controller.signal,
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.detail || "The review couldn’t finish. Try again.");
    if (controller.signal.aborted) return;
    report = data;
    const heading = document.createElement("tr");
    for (const title of ["Row", ...report.columns, "Status", "Issues"]) {
      const cell = document.createElement("th"); cell.scope = "col"; cell.textContent = title; heading.append(cell);
    }
    document.querySelector("#result-head").replaceChildren(heading);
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
  loadReport(selectedFile);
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
