import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";

export type CommandItem = { id: string; label: string; hint: string; to: string };

export function CommandPalette({
  open,
  items,
  onClose,
}: {
  open: boolean;
  items: CommandItem[];
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const listId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const needle = query.trim().toLowerCase();
  const matches = items.filter((item) => `${item.label} ${item.hint}`.toLowerCase().includes(needle));
  const current = matches[Math.min(active, Math.max(matches.length - 1, 0))];

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(0);
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    inputRef.current?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      onCloseRef.current();
    }
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      previous?.focus();
    };
  }, [open]);

  if (!open) return null;

  function choose(item: CommandItem) {
    onClose();
    navigate(item.to);
  }

  return (
    <div className="fixed inset-0 z-30 flex items-start justify-center bg-[#12151a]/40 px-4 pt-[12vh] backdrop-blur-sm" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Commands"
        className="panel grid w-full max-w-[560px] overflow-hidden"
        onKeyDown={(event) => {
          if (event.key !== "Tab" || !dialogRef.current) return;
          const focusable = [...dialogRef.current.querySelectorAll<HTMLElement>("input, button:not([tabindex='-1'])")];
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
      >
        <div className="command-search">
        <input
          ref={inputRef}
          role="combobox"
          aria-label="Search commands"
          aria-expanded="true"
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={current ? `${listId}-${current.id}` : undefined}
          className="command-search-input"
          placeholder="Search pages, questions, experiments and pathways"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setActive((index) => Math.min(index + 1, Math.max(matches.length - 1, 0)));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setActive((index) => Math.max(index - 1, 0));
            } else if (event.key === "Enter" && current) {
              event.preventDefault();
              choose(current);
            }
          }}
        />
          <button type="button" className="btn" onClick={onClose}>Close</button>
        </div>
        <div id={listId} role="listbox" aria-label="Commands" className="max-h-80 overflow-auto p-2">
          {matches.length === 0 ? <div role="option" aria-selected="false" aria-disabled="true" className="muted px-3 py-2 text-sm">No matches.</div> : null}
          {matches.map((item, index) => (
            <button
              key={item.id}
              id={`${listId}-${item.id}`}
              type="button"
              role="option"
              aria-selected={item.id === current?.id}
              tabIndex={-1}
              className={`flex h-10 w-full items-center gap-3 rounded-xl px-3 text-left ${item.id === current?.id ? "bg-[var(--selected)]" : ""}`}
              onMouseEnter={() => setActive(index)}
              onClick={() => choose(item)}
            >
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              <span className="muted shrink-0 text-xs">{item.hint}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
