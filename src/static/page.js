// Shared by the Files and Logs pages: time range, filters, auto-refresh and the text window.

const REFRESH_MS = 5000;
const $ = (selector) => document.querySelector(selector);

export function cell(text, className) {
  const td = document.createElement("td");
  td.textContent = text ?? "";
  if (className) td.className = className;
  return td;
}

export function row(...cells) {
  const tr = document.createElement("tr");
  tr.append(...cells);
  return tr;
}

export function viewCell(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "link";
  button.textContent = "View";
  button.setAttribute("aria-label", label);
  button.addEventListener("click", onClick);
  const td = document.createElement("td");
  td.append(button);
  return td;
}

const dialog = $("#text");
let latestText = 0;

function setText(message, content) {
  $("#text-message").textContent = message;
  $("#text-message").hidden = !message;
  $("#text-content").textContent = content;
  $("#text-content").hidden = !content;
}

// `load` returns the text to show, as { content } or { message }.
export async function showText(title, load) {
  const request = ++latestText;
  $("#text-title").textContent = title;
  setText("Loading…", "");
  dialog.showModal();
  let result;
  try {
    result = await load();
  } catch {
    result = { message: "Can't load this. Close the window and try again." };
  }
  // Ignore the result if the window was closed or another one opened meanwhile.
  if (request === latestText) setText(result.message ?? "", result.content ?? "");
}

dialog.addEventListener("close", () => {
  latestText++;
  setText("", "");
});
// The dialog's own padding also targets the dialog, so check the position to detect a click outside it.
dialog.addEventListener("click", (event) => {
  const box = dialog.getBoundingClientRect();
  const inside =
    event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
  if (event.target === dialog && !inside) dialog.close();
});

/**
 * Runs a page.
 * - url(minutes, filter): where to load the data from
 * - view(data, filter): returns { counts, rows, note } to show
 * - noun: what the rows are called when there are none
 * - reloadOnFilter: whether the server does the filtering
 * Returns a function that refreshes the table right away.
 */
export function startPage({ url, view, noun, reloadOnFilter = false }) {
  const input = $("#minutes");
  const presets = document.querySelectorAll("button[data-minutes]");
  const filters = document.querySelectorAll("button[data-filter]");

  let minutes = 30;
  let filter = "all";
  let data = null; // null until the current selection has loaded
  let updatedAt = null;
  let latestRequest = 0;

  function render() {
    const { counts, rows, note } = data ? view(data, filter) : { counts: {}, rows: [] };
    for (const button of filters) {
      button.querySelector("b").textContent = counts[button.dataset.filter] ?? "–";
      button.setAttribute("aria-pressed", button.dataset.filter === filter);
    }
    $("#rows").replaceChildren(...rows);
    $("#note").textContent = note ?? "";
    $("#note").hidden = !note;
    const span = minutes === 1 ? "minute" : `${minutes} minutes`;
    const kind = filter === "all" ? noun : `${filter} ${noun}`;
    $("#empty").textContent = data ? `No ${kind} in the last ${span}.` : "Loading…";
    $("#empty").hidden = rows.length > 0;
  }

  async function refresh() {
    const request = ++latestRequest;
    try {
      const response = await fetch(url(minutes, filter));
      // Logged out, or a new password is needed: the server redirects to the right page.
      if (response.status === 401 || response.status === 403) return location.assign("/");
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result = await response.json();
      if (request !== latestRequest) return; // a newer request has replaced this one
      // Leave the table alone when nothing changed, so text selection survives the refresh.
      const changed = JSON.stringify(result) !== JSON.stringify(data);
      data = result;
      updatedAt = new Date();
      $("#problem").hidden = true;
      if (changed) render();
    } catch {
      if (request !== latestRequest) return;
      $("#problem").textContent = updatedAt
        ? `Can't load ${noun}. Showing results from ${updatedAt.toLocaleTimeString()}. Retrying…`
        : `Can't load ${noun}. Retrying…`;
      $("#problem").hidden = false;
    }
  }

  function reload() {
    data = null;
    updatedAt = null;
    render();
    refresh();
  }

  function setMinutes(value) {
    minutes = value;
    input.value = value;
    for (const button of presets) button.setAttribute("aria-pressed", Number(button.dataset.minutes) === value);
    // The time range is kept in the URL so it survives a reload, a bookmark or a switch between pages.
    history.replaceState(null, "", `?minutes=${value}`);
    for (const link of document.querySelectorAll("nav a")) link.search = `?minutes=${value}`;
    reload();
  }

  function applyInput() {
    if (input.reportValidity() && input.valueAsNumber !== minutes) setMinutes(input.valueAsNumber);
  }

  input.addEventListener("change", applyInput);
  $("#window").addEventListener("submit", (event) => {
    event.preventDefault();
    applyInput();
  });
  for (const button of presets) {
    button.addEventListener("click", () => setMinutes(Number(button.dataset.minutes)));
  }
  for (const button of filters) {
    button.addEventListener("click", () => {
      filter = button.dataset.filter;
      if (reloadOnFilter) reload();
      else render();
    });
  }

  input.value = new URLSearchParams(location.search).get("minutes") ?? 30;
  setMinutes(input.checkValidity() ? input.valueAsNumber : 30);
  setInterval(refresh, REFRESH_MS);
  return refresh;
}
