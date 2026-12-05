import { Check, SunMoon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { applyAppearance, readAppearance, type Appearance } from "@/features/shell/appearance";

const OPTIONS: { id: Appearance; label: string }[] = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "system", label: "System" },
];

export function AppearanceMenu({ variant = "rail" }: { variant?: "rail" | "list" }) {
  const [choice, setChoice] = useState<Appearance>(() => readAppearance());
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = OPTIONS.find((option) => option.id === choice)?.label ?? "System";

  useEffect(() => {
    if (!open) return;
    function onPointer(event: MouseEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  function choose(next: Appearance) {
    applyAppearance(next);
    setChoice(next);
    setOpen(false);
  }

  if (variant === "list") {
    return (
      <div className="mt-4 grid gap-1" role="group" aria-label="Appearance">
        <p className="px-3 text-xs text-[var(--muted)]">Appearance</p>
        {OPTIONS.map((option) => (
          <button key={option.id} type="button" className="nav-row flex items-center justify-between" aria-pressed={choice === option.id} onClick={() => choose(option.id)}>
            {option.label}
            {choice === option.id ? <Check aria-hidden size={16} /> : null}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div ref={root} className="relative">
      <button type="button" className="rail-link" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        <SunMoon aria-hidden size={16} />
        <span className="rail-label min-w-0 flex-1 truncate text-left">Appearance</span>
        <span className="rail-label text-xs text-[var(--rail-muted)]">{current}</span>
      </button>
      {open ? (
        <div role="menu" aria-label="Appearance" className="appearance-menu">
          {OPTIONS.map((option) => (
            <button key={option.id} type="button" role="menuitemradio" aria-checked={choice === option.id} onClick={() => choose(option.id)}>
              {option.label}
              {choice === option.id ? <Check aria-hidden size={14} /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
