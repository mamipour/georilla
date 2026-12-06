import { Check, SunMoon } from "lucide-react";
import { useState } from "react";
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@/components/Menu";
import { applyAppearance, readAppearance, type Appearance } from "@/features/shell/appearance";

const OPTIONS: { id: Appearance; label: string }[] = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "system", label: "System" },
];

export function AppearanceMenu({ variant = "rail" }: { variant?: "rail" | "list" }) {
  const [choice, setChoice] = useState<Appearance>(() => readAppearance());
  const current = OPTIONS.find((option) => option.id === choice)?.label ?? "System";

  function choose(next: Appearance) {
    applyAppearance(next);
    setChoice(next);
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
    <Menu>
      <MenuTrigger asChild>
        <button type="button" className="rail-link">
          <SunMoon aria-hidden size={16} />
          <span className="rail-label min-w-0 flex-1 truncate text-left">Appearance</span>
          <span className="rail-label text-xs text-[var(--rail-muted)]">{current}</span>
        </button>
      </MenuTrigger>
      <MenuContent side="right" align="end" aria-label="Appearance" className="min-w-[160px]">
        <MenuRadioGroup value={choice} onValueChange={(next) => choose(next as Appearance)}>
          {OPTIONS.map((option) => (
            <MenuRadioItem key={option.id} value={option.id}>{option.label}</MenuRadioItem>
          ))}
        </MenuRadioGroup>
      </MenuContent>
    </Menu>
  );
}
