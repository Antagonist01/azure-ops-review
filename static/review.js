const file = document.querySelector("#file");
const zone = document.querySelector("#drop-zone");
const fileLabel = document.querySelector("#file-label");
const form = document.querySelector("#upload-form");
const submit = document.querySelector("#submit");
const sample = document.querySelector("#sample");
const download = document.querySelector("#download");
const downloadLabel = document.querySelector("#download-label");
const duplicateNote = document.querySelector("#duplicate-note");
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
let report;
let selectedFile;
let filter = "all";
let page = 1;
let pending;

function selectFile(value) {
  selectedFile = value;
  fileLabel.textContent = value?.name ?? "Choose or drop a CSV";
  submit.disabled = !value || !!pending;
}

file.addEventListener("change", () => selectFile(file.files[0]));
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
    for (const value of [row.row, row.record_id, row.team, row.occurred_on, row.duration_minutes]) {
      tr.insertCell().textContent = value === "" || value == null ? "—" : value;
    }
    const details = document.createElement("span");
    details.className = "mobile-details";
    details.textContent = [`Row ${row.row}`, row.team, row.occurred_on,
      row.duration_minutes == null ? "" : `${row.duration_minutes} min`].filter(Boolean).join(" · ");
    tr.cells[1].append(details);
    const badge = document.createElement("span");
    badge.className = `badge ${row.status}`;
    badge.textContent = labels[row.status];
    tr.insertCell().append(badge);
    tr.insertCell().textContent = row.issues.join(" ") || "—";
  }
  if (!matching.length) {
    const cell = rows.insertRow().insertCell();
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

function filterRows(status) {
  filter = status;
  page = 1;
  duplicateNote.hidden = status !== "duplicate";
  for (const option of filters) {
    option.setAttribute("aria-pressed", String(option.dataset.filter === status));
  }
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
  downloadLabel.textContent = "Export ready rows";
  submit.disabled = true;
  result.setAttribute("aria-busy", "true");
  showMessage(source ? "Reviewing CSV…" : "Loading sample…");
  try {
    if (source?.size > 512 * 1024) throw new Error("Choose a CSV file under 512 KB.");
    const response = await fetch(source ? "/api/review" : "/api/sample", {
      method: source ? "POST" : "GET",
      body: source,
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
    const readyCount = report.counts.ready;
    download.disabled = !readyCount;
    if (readyCount) {
      downloadLabel.textContent = `Export ${readyCount.toLocaleString()} ready ${readyCount === 1 ? "row" : "rows"}`;
    }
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
      submit.disabled = !selectedFile;
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  if (selectedFile) loadReport(selectedFile);
});
sample.addEventListener("click", () => loadReport());
download.addEventListener("click", () => {
  if (!report?.clean_csv) return;
  const address = URL.createObjectURL(new Blob([report.clean_csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = address;
  link.download = "ops-ready-rows.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 1000);
});

loadReport();
