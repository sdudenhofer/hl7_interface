import { cell, row, showText, startPage, viewCell } from "./page.js";

const LABELS = { processed: "✓ Processed", failed: "✕ Failed", waiting: "… Waiting" };
const TONES = { processed: "good", failed: "bad", waiting: "muted" };

// `read` turns the response into the text to show, as { content } or { message }.
async function load(kind, file, read) {
  const query = new URLSearchParams({ filename: file.filename, received_at: file.received_at });
  const response = await fetch(`/api/files/${kind}?${query}`);
  if (response.status === 404) return { message: (await response.json()).detail };
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return read(response);
}

async function readRaw(response) {
  // HL7 ends lines with a bare carriage return, which browsers don't show as a line break.
  const content = (await response.text()).replace(/\r\n?/g, "\n");
  return content ? { content } : { message: "This file is empty." };
}

async function readMapped(response) {
  const mapped = await response.json();
  if (!mapped.length) return { message: "There are no mappings yet. Administrators can add them on the Mappings page." };
  return { content: mapped.map(({ name, values }) => `${name}: ${values.join(", ") || "–"}`).join("\n") };
}

function fileRow(file) {
  return row(
    cell(LABELS[file.status], `status ${TONES[file.status]}`),
    cell(file.filename),
    cell(new Date(file.received_at).toLocaleString()),
    cell(file.message_type),
    cell(file.control_id),
    viewCell(`View raw data for ${file.filename}`, () => showText(file.filename, () => load("raw", file, readRaw))),
    // Only valid messages can be mapped.
    file.status === "processed"
      ? viewCell(`View mapped data for ${file.filename}`, () =>
          showText(file.filename, () => load("mapped", file, readMapped)),
        )
      : cell(""),
    cell(file.error),
  );
}

const refresh = startPage({
  noun: "files",
  url: (minutes) => `/api/files?minutes=${minutes}`,
  view(files, filter) {
    const counts = { all: files.length, processed: 0, failed: 0, waiting: 0 };
    for (const file of files) counts[file.status]++;
    return { counts, rows: files.filter((file) => filter === "all" || file.status === filter).map(fileRow) };
  },
});

const generate = document.querySelector("#generate");
const generated = document.querySelector("#generated");

generate.addEventListener("click", async () => {
  generate.disabled = true;
  generated.textContent = "Generating…";
  try {
    const response = await fetch("/api/generate_data", { method: "POST" });
    // Logged out, or a new password is needed: the server redirects to the right page.
    if (response.status === 401 || response.status === 403) return location.assign("/");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { count } = await response.json();
    generated.textContent = `Generated ${count} test ${count === 1 ? "file" : "files"}.`;
    refresh();
  } catch {
    generated.textContent = "Can't generate test data. Try again.";
  } finally {
    generate.disabled = false;
  }
});
