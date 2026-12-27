import { cell, row, showText, startPage, viewCell } from "./page.js";

const LABELS = { processed: "✓ Processed", failed: "✕ Failed", waiting: "… Waiting" };
const TONES = { processed: "good", failed: "bad", waiting: "muted" };

async function loadRaw(file) {
  const query = new URLSearchParams({ filename: file.filename, received_at: file.received_at });
  const response = await fetch(`/api/files/raw?${query}`);
  if (response.status === 404) return { message: (await response.json()).detail };
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  // HL7 ends lines with a bare carriage return, which browsers don't show as a line break.
  const content = (await response.text()).replace(/\r\n?/g, "\n");
  return content ? { content } : { message: "This file is empty." };
}

function fileRow(file) {
  return row(
    cell(LABELS[file.status], `status ${TONES[file.status]}`),
    cell(file.filename),
    cell(new Date(file.received_at).toLocaleString()),
    cell(file.message_type),
    cell(file.control_id),
    viewCell(`View raw data for ${file.filename}`, () => showText(file.filename, () => loadRaw(file))),
    cell(file.error),
  );
}

startPage({
  noun: "files",
  url: (minutes) => `/api/files?minutes=${minutes}`,
  view(files, filter) {
    const counts = { all: files.length, processed: 0, failed: 0, waiting: 0 };
    for (const file of files) counts[file.status]++;
    return { counts, rows: files.filter((file) => filter === "all" || file.status === filter).map(fileRow) };
  },
});
