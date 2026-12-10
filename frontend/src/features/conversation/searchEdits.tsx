import { ChevronDown, ChevronUp, MoreHorizontal } from "lucide-react";
import { useState } from "react";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/Menu";
import { insertRow, moveRow, searchBrief, updateRow, type EditableRow } from "@/features/conversation/searchOperations";
import { Button } from "@/components/Button";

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
  return (
    <div className="row-actions relative flex shrink-0">
      {reorder ? (
        <>
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Move up" disabled={index === 0} onClick={() => onMove(-1)}>
            <ChevronUp aria-hidden size={16} />
          </Button>
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Move down" disabled={index === count - 1} onClick={() => onMove(1)}>
            <ChevronDown aria-hidden size={16} />
          </Button>
        </>
      ) : null}
      <Menu>
        <MenuTrigger asChild>
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Row actions">
            <MoreHorizontal aria-hidden size={16} />
          </Button>
        </MenuTrigger>
        <MenuContent align="end" aria-label="Row actions" className="min-w-[168px]">
          <MenuItem onSelect={onEdit}>{editing ? "Done" : "Edit"}</MenuItem>
          <MenuItem onSelect={() => onInsert(index)}>Insert above</MenuItem>
          <MenuItem onSelect={() => onInsert(index + 1)}>Insert below</MenuItem>
          {reorder ? <MenuItem danger onSelect={onRemove}>Remove</MenuItem> : null}
        </MenuContent>
      </Menu>
    </div>
  );
}
