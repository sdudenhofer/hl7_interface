import { cell, row, showText, startPage, viewCell } from "./page.js";

const LABELS = { info: "Info", warning: "! Warning", error: "✕ Error" };
const TONES = { info: "muted", warning: "warn", error: "bad" };

function logRow(entry) {
  const time = new Date(entry.logged_at).toLocaleString();
  return row(
    cell(LABELS[entry.level], `status ${TONES[entry.level]}`),
    cell(time),
    cell(entry.source),
    entry.exception
      ? viewCell(`View error trace from ${time}`, () => showText(entry.message, () => ({ content: entry.exception })))
      : cell(""),
    cell(entry.message),
  );
}

startPage({
  noun: "log entries",
  reloadOnFilter: true,
  url: (minutes, filter) => `/api/logs?minutes=${minutes}${filter === "all" ? "" : `&level=${filter}`}`,
  view({ counts, entries }, filter) {
    const total = counts[filter];
    return {
      counts,
      rows: entries.map(logRow),
      note: entries.length < total ? `Showing the newest ${entries.length} of ${total} entries.` : "",
    };
  },
});
