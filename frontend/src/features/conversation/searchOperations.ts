const CITE = /\uE200cite\uE202.*?\uE201\s*/g;
const WORDLIM = /\[wordlim:\s*\d+\]\s*/gi;
const CRAWL_META = /^(?:(?:Published|Crawled):[^;]*;\s*)+/i;

export function searchBrief(snippet: string) {
  return snippet.replace(CITE, "").replace(WORDLIM, "").replace(CRAWL_META, "").trim();
}

export type EditableRow = {
  url: string;
  title: string;
  snippet: string;
  position?: number | null;
  origin?: "results" | "sources" | "both";
  opened_later?: boolean;
  found_later?: boolean;
};

export function searchOperations(original: EditableRow[], edited: EditableRow[]) {
  const operations: Record<string, unknown>[] = [];
  const originalUrls = new Set(original.map((row) => row.url));
  edited.forEach((row, index) => {
    if (!row.url || originalUrls.has(row.url)) return;
    operations.push({ op: "insert", index, result: { url: row.url, title: row.title, snippet: row.snippet } });
  });
  for (const row of original) {
    if (!edited.some((item) => item.url === row.url)) operations.push({ op: "remove", url: row.url });
  }
  for (const row of edited) {
    const before = original.find((item) => item.url === row.url);
    if (!before) continue;
    if (before.title !== row.title || before.snippet !== row.snippet) {
      operations.push({ op: "replace", url: row.url, title: row.title, snippet: row.snippet });
    }
  }
  const editedUrls = edited.map((row) => row.url).filter(Boolean);
  const sameOrder = original.map((row) => row.url).join("\n") === editedUrls.join("\n");
  if (!sameOrder && editedUrls.length) operations.push({ op: "reorder", urls: editedUrls });
  return operations;
}

export function updateRow(rows: EditableRow[], index: number, patch: Partial<EditableRow>) {
  return rows.map((row, item) => item === index ? { ...row, ...patch } : row);
}

export function insertRow(rows: EditableRow[], index: number): EditableRow[] {
  const next = [...rows];
  next.splice(index, 0, { position: index + 1, url: "", title: "", snippet: "" });
  return next;
}

export function moveRow(rows: EditableRow[], index: number, delta: number) {
  const next = [...rows];
  const [row] = next.splice(index, 1);
  next.splice(index + delta, 0, row);
  return next;
}
