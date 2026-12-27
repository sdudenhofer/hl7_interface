const REFRESH_MS = 5000;
const LABELS = { processed: "✓ Processed", failed: "✕ Failed", waiting: "… Waiting" };

const input = document.querySelector("#minutes");
const rows = document.querySelector("#files");
const empty = document.querySelector("#empty");
const problem = document.querySelector("#problem");
const rawDialog = document.querySelector("#raw");
const rawTitle = document.querySelector("#raw-title");
const rawMessage = document.querySelector("#raw-message");
const rawContent = document.querySelector("#raw-content");
const presets = document.querySelectorAll("button[data-minutes]");
const filters = document.querySelectorAll("button[data-status]");

let minutes = 30;
let statusFilter = "all";
let files = null; // null until the current time range has loaded
let updatedAt = null;
let latestRequest = 0;
let latestRaw = 0;

function cell(text, className) {
  const td = document.createElement("td");
  td.textContent = text ?? "";
  if (className) td.className = className;
  return td;
}

function rawCell(file) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "link";
  button.textContent = "View";
  button.setAttribute("aria-label", `View raw data for ${file.filename}`);
  button.addEventListener("click", () => showRaw(file));
  const td = document.createElement("td");
  td.append(button);
  return td;
}

function setRaw(message, content) {
  rawMessage.textContent = message;
  rawMessage.hidden = !message;
  rawContent.textContent = content;
  rawContent.hidden = !content;
}

async function showRaw(file) {
  const request = ++latestRaw;
  rawTitle.textContent = file.filename;
  setRaw("Loading…", "");
  rawDialog.showModal();
  let message = "";
  let content = "";
  try {
    const query = new URLSearchParams({ filename: file.filename, received_at: file.received_at });
    const response = await fetch(`/api/files/raw?${query}`);
    if (response.ok) {
      // HL7 often ends lines with a bare carriage return, which browsers don't show as a line break.
      content = (await response.text()).replace(/\r\n?/g, "\n");
      if (!content) message = "This file is empty.";
    } else if (response.status === 404) {
      message = (await response.json()).detail;
    } else {
      throw new Error(`HTTP ${response.status}`);
    }
  } catch {
    message = "Can't load the raw data. Close this window and try again.";
  }
  if (request === latestRaw) setRaw(message, content); // ignore if another file was opened meanwhile
}

function row(file) {
  const tr = document.createElement("tr");
  tr.append(
    cell(LABELS[file.status], `status ${file.status}`),
    cell(file.filename),
    cell(new Date(file.received_at).toLocaleString()),
    cell(file.message_type),
    cell(file.control_id),
    rawCell(file),
    cell(file.error),
  );
  return tr;
}

function render() {
  const matching = (name) => (name === "all" ? files : files.filter((file) => file.status === name));
  for (const button of filters) {
    const name = button.dataset.status;
    button.querySelector("b").textContent = files ? matching(name).length : "–";
    button.setAttribute("aria-pressed", name === statusFilter);
  }

  const shown = files ? matching(statusFilter) : [];
  rows.replaceChildren(...shown.map(row));
  empty.hidden = shown.length > 0;
  if (!files) {
    empty.textContent = "Loading…";
  } else {
    const span = minutes === 1 ? "minute" : `${minutes} minutes`;
    empty.textContent = files.length
      ? `No ${statusFilter} files in the last ${span}.`
      : `No files received in the last ${span}.`;
  }
}

async function refresh() {
  const request = ++latestRequest;
  try {
    const response = await fetch(`/api/files?minutes=${minutes}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    if (request !== latestRequest) return; // a newer request has replaced this one
    // Leave the table alone when nothing changed, so text selection survives the refresh.
    const changed = JSON.stringify(result) !== JSON.stringify(files);
    files = result;
    updatedAt = new Date();
    problem.hidden = true;
    if (changed) render();
  } catch {
    if (request !== latestRequest) return;
    problem.textContent = updatedAt
      ? `Can't load files. Showing results from ${updatedAt.toLocaleTimeString()}. Retrying…`
      : "Can't load files. Retrying…";
    problem.hidden = false;
  }
}

function setMinutes(value) {
  minutes = value;
  input.value = value;
  for (const button of presets) button.setAttribute("aria-pressed", Number(button.dataset.minutes) === value);
  history.replaceState(null, "", `?minutes=${value}`);
  files = null;
  updatedAt = null;
  render();
  refresh();
}

function applyInput() {
  if (input.reportValidity() && input.valueAsNumber !== minutes) setMinutes(input.valueAsNumber);
}

input.addEventListener("change", applyInput);
document.querySelector("#window").addEventListener("submit", (event) => {
  event.preventDefault();
  applyInput();
});
for (const button of presets) {
  button.addEventListener("click", () => setMinutes(Number(button.dataset.minutes)));
}
for (const button of filters) {
  button.addEventListener("click", () => {
    statusFilter = button.dataset.status;
    render();
  });
}

rawDialog.addEventListener("close", () => {
  latestRaw++;
  setRaw("", "");
});
// The dialog's own padding also targets the dialog, so check the position to detect a click outside it.
rawDialog.addEventListener("click", (event) => {
  const box = rawDialog.getBoundingClientRect();
  const inside =
    event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
  if (event.target === rawDialog && !inside) rawDialog.close();
});

// The time range is kept in the URL so it survives a reload and can be bookmarked.
input.value = new URLSearchParams(location.search).get("minutes") ?? 30;
setMinutes(input.checkValidity() ? input.valueAsNumber : 30);
setInterval(refresh, REFRESH_MS);
