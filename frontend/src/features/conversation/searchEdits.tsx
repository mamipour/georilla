import { ChevronDown, ChevronUp, MoreHorizontal } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { insertRow, moveRow, searchBrief, updateRow, type EditableRow } from "@/features/conversation/searchOperations";

export function SearchResultEditor({
  rows,
  onChange,
  metaEditable = true,
  reorder = true,
}: {
  rows: EditableRow[];
  onChange: (rows: EditableRow[]) => void;
  metaEditable?: boolean;
  /** False hides moving and removing rows, for callers that cannot express them. */
  reorder?: boolean;
}) {
  const [editing, setEditing] = useState<number | null>(null);
  return (
    <section aria-label="Delivered">
      <h3 className="text-sm font-medium">Delivered</h3>
      <ol className="mt-2 grid gap-3">
        {rows.map((row, index) => (
          <li key={index} className="grid gap-1">
            <div className="flex items-start justify-between gap-2">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <span className="muted">{row.position ?? index + 1}</span>
                {row.origin ? <OriginPills origin={row.origin} /> : null}
                {row.opened_later ? <span className="step-chip">opened later</span> : null}
                {row.found_later ? <span className="step-chip">found later</span> : null}
              </div>
              <RowActions
                index={index}
                count={rows.length}
                editing={editing === index}
                reorder={reorder}
                onEdit={() => setEditing(editing === index ? null : index)}
                onRemove={() => onChange(rows.filter((_, item) => item !== index))}
                onInsert={(at) => onChange(insertRow(rows, at))}
                onMove={(delta) => onChange(moveRow(rows, index, delta))}
              />
            </div>
            {editing === index ? (
              <div className="grid gap-1">
                {metaEditable ? <input aria-label="Title" className="rounded border px-2 py-1" value={row.title} onChange={(event) => onChange(updateRow(rows, index, { title: event.target.value }))} /> : null}
                <input aria-label="URL" className="rounded border px-2 py-1" value={row.url} onChange={(event) => onChange(updateRow(rows, index, { url: event.target.value }))} />
                {metaEditable ? <textarea aria-label="Snippet" rows={4} className="step-scroll w-full min-w-0 resize-y rounded border px-2 py-1" value={row.snippet} onChange={(event) => onChange(updateRow(rows, index, { snippet: event.target.value }))} /> : null}
              </div>
            ) : row.url ? (
              <a className="step-result-title" href={row.url} target="_blank" rel="noopener noreferrer">{row.title || row.url}</a>
            ) : <span>{row.title || "Empty result"}</span>}
            {editing === index || !searchBrief(row.snippet) ? null : <p className="step-result-snippet">{searchBrief(row.snippet)}</p>}
          </li>
        ))}
      </ol>
      {rows.length ? null : <p className="muted mt-2">No results.</p>}
    </section>
  );
}

function OriginPills({ origin }: { origin: NonNullable<EditableRow["origin"]> }) {
  const names = origin === "both" ? ["results", "sources"] as const : [origin];
  return names.map((name) => <span key={name} className={`origin-${name}`}>{name}</span>);
}

function RowActions({
  index,
  count,
  editing,
  reorder,
  onEdit,
  onRemove,
  onInsert,
  onMove,
}: {
  index: number;
  count: number;
  editing: boolean;
  reorder: boolean;
  onEdit: () => void;
  onRemove: () => void;
  onInsert: (at: number) => void;
  onMove: (delta: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState({ top: 0, right: 0 });
  const root = useRef<HTMLDivElement>(null);
  const more = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const first = menu.current?.querySelector<HTMLButtonElement>("[role='menuitem']");
    first?.focus();
    function onPointer(event: MouseEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    function onScroll() {
      setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [open]);

  function toggle() {
    const rect = more.current?.getBoundingClientRect();
    if (!rect) return;
    const height = 148;
    const top = rect.bottom + 4 + height > window.innerHeight ? Math.max(8, rect.top - 4 - height) : rect.bottom + 4;
    setPlace({ top, right: Math.max(8, window.innerWidth - rect.right) });
    setOpen((value) => !value);
  }

  function choose(action: () => void) {
    setOpen(false);
    action();
    more.current?.focus();
  }

  function onKey(event: KeyboardEvent) {
    if (!open) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      more.current?.focus();
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const items = [...(menu.current?.querySelectorAll<HTMLButtonElement>("[role='menuitem']") ?? [])];
    const current = items.indexOf(document.activeElement as HTMLButtonElement);
    const next = event.key === "ArrowDown" ? current + 1 : current - 1;
    items[(next + items.length) % items.length]?.focus();
  }

  return (
    <div ref={root} className="row-actions relative flex shrink-0" onKeyDown={onKey}>
      {reorder ? (
        <>
          <button type="button" className="icon-btn" aria-label="Move up" disabled={index === 0} onClick={() => onMove(-1)}>
            <ChevronUp aria-hidden size={16} />
          </button>
          <button type="button" className="icon-btn" aria-label="Move down" disabled={index === count - 1} onClick={() => onMove(1)}>
            <ChevronDown aria-hidden size={16} />
          </button>
        </>
      ) : null}
      <button ref={more} type="button" className="icon-btn" aria-label="Row actions" aria-haspopup="menu" aria-expanded={open} onClick={toggle}>
        <MoreHorizontal aria-hidden size={16} />
      </button>
      {open ? (
        <div ref={menu} role="menu" aria-label="Row actions" className="row-menu" style={{ top: place.top, right: place.right }}>
          <button type="button" role="menuitem" onClick={() => choose(onEdit)}>{editing ? "Done" : "Edit"}</button>
          <button type="button" role="menuitem" onClick={() => choose(() => onInsert(index))}>Insert above</button>
          <button type="button" role="menuitem" onClick={() => choose(() => onInsert(index + 1))}>Insert below</button>
          {reorder ? (
            <button type="button" role="menuitem" className="row-menu-remove" onClick={() => choose(onRemove)}>Remove</button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
