import { ChevronUp, LogOut, Monitor, Moon, Sun, UserRound } from "lucide-react";
import { DropdownMenu as Primitive } from "radix-ui";
import { useRef, useState } from "react";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/Menu";
import { applyAppearance, readAppearance, type Appearance } from "@/features/shell/appearance";

export type Me = { username: string; created_at?: string };

const THEMES: { id: Appearance; label: string; icon: typeof Sun }[] = [
  { id: "light", label: "Light", icon: Sun },
  { id: "system", label: "System", icon: Monitor },
  { id: "dark", label: "Dark", icon: Moon },
];

const joined = (iso?: string) =>
  iso ? `Joined ${new Date(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" })}` : "";

/** Who is signed in, at the foot of the navigation. Opens your account, the theme and Sign out. */
export function AccountMenu({ me, onAccount, onSignOut, variant = "rail" }: {
  me?: Me;
  /** Called with the menu button, so the account dialog can give focus back to it. */
  onAccount: (opener: HTMLElement | null) => void;
  onSignOut: () => void;
  variant?: "rail" | "menu";
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const [theme, setTheme] = useState<Appearance>(() => readAppearance());
  const name = me?.username ?? "…";

  function choose(next: string) {
    applyAppearance(next as Appearance);
    setTheme(next as Appearance);
  }

  return (
    <Menu>
      <MenuTrigger asChild>
        <button ref={trigger} type="button" className={variant === "rail" ? "rail-link account-trigger" : "nav-row account-trigger"}>
          <span className="avatar" aria-hidden>{name.slice(0, 1).toUpperCase()}</span>
          <span className="rail-label min-w-0 flex-1 truncate text-left text-sm font-medium">{name}<span className="sr-only">, account menu</span></span>
          <ChevronUp aria-hidden size={16} className="rail-label text-[var(--rail-muted)]" />
        </button>
      </MenuTrigger>
      <MenuContent side={variant === "rail" ? "top" : "bottom"} align="start" className="account-menu">
        <Primitive.Label className="account-menu-head">
          <span className="block truncate text-sm font-medium">{name}</span>
          {me?.created_at ? <span className="muted block text-xs">{joined(me.created_at)}</span> : null}
        </Primitive.Label>
        <Primitive.Separator className="menu-sep" />
        <MenuItem onSelect={() => onAccount(trigger.current)}>
          <UserRound aria-hidden size={16} />My account
        </MenuItem>
        <Primitive.RadioGroup value={theme} onValueChange={choose} className="segmented" aria-label="Theme">
          {THEMES.map(({ id, label, icon: Icon }) => (
            <Primitive.RadioItem key={id} value={id} className="segment" onSelect={(event) => event.preventDefault()}>
              <Icon aria-hidden size={14} />{label}
            </Primitive.RadioItem>
          ))}
        </Primitive.RadioGroup>
        <Primitive.Separator className="menu-sep" />
        <MenuItem onSelect={onSignOut}>
          <LogOut aria-hidden size={16} />Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
