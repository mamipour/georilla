import { Command } from "cmdk";
import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Dialog } from "@/components/Dialog";

export type CommandItem = { id: string; label: string; hint: string; to: string };

const HEADING: Record<string, string> = {
  Workspace: "Pages",
  Project: "Projects",
  Conversation: "Conversations",
  Question: "Questions",
  Experiment: "Experiments",
  Pathway: "Pathways",
};

/** Search across the app (Ctrl K). The list is cmdk's: it ranks matches as you type and moves
 *  with the arrow keys; Enter opens the highlighted row. */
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
  const [query, setQuery] = useState("");
  useEffect(() => {
    if (open) setQuery("");
  }, [open]);

  // Every word typed must appear in the row or its kind. Rows that start with what was typed
  // come first; the rest keep their order. Rows are grouped by what they are.
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = items
    .filter((item) => {
      const text = `${item.label} ${HEADING[item.hint] ?? item.hint}`.toLowerCase();
      return words.every((word) => text.includes(word));
    })
    .map((item, index) => ({ item, index, first: item.label.toLowerCase().startsWith(query.trim().toLowerCase()) }))
    .sort((left, right) => Number(right.first) - Number(left.first) || left.index - right.index)
    .map((entry) => entry.item);
  const groups: { hint: string; items: CommandItem[] }[] = [];
  for (const item of matches) {
    const group = groups.find((entry) => entry.hint === item.hint);
    if (group) group.items.push(item);
    else groups.push({ hint: item.hint, items: [item] });
  }

  function choose(item: CommandItem) {
    onClose();
    navigate(item.to);
  }

  return (
    <Dialog open={open} onClose={onClose} label="Search" top className="command w-full max-w-[600px] overflow-hidden p-0">
      <Command label="Search commands" loop shouldFilter={false}>
        <div className="command-search">
          <Search aria-hidden size={18} className="ml-2 shrink-0 text-[var(--muted)]" />
          <Command.Input
            className="command-search-input"
            placeholder="Search pages, questions, experiments and pathways"
            value={query}
            onValueChange={setQuery}
          />
          <kbd className="kbd mr-1">Esc</kbd>
        </div>
        <Command.List aria-label="Results" className="command-list">
          <Command.Empty className="muted px-3 py-6 text-center text-sm">Nothing matches “{query}”.</Command.Empty>
          {groups.map((group) => (
            <Command.Group key={group.hint} heading={HEADING[group.hint] ?? group.hint} className="command-group">
              {group.items.map((item) => (
                // The value is the id, so two rows with the same words stay two rows.
                <Command.Item key={item.id} value={item.id} className="command-item" onSelect={() => choose(item)}>
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                </Command.Item>
              ))}
            </Command.Group>
          ))}
        </Command.List>
      </Command>
    </Dialog>
  );
}
