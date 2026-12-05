export type Appearance = "light" | "dark" | "system";

const KEY = "appearance";

export function readAppearance(): Appearance {
  try {
    const stored = localStorage.getItem(KEY);
    if (stored === "light" || stored === "dark" || stored === "system") return stored;
  } catch {
    /* private mode */
  }
  return "system";
}

export function systemIsDark() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function applyAppearance(choice: Appearance) {
  const dark = choice === "dark" || (choice === "system" && systemIsDark());
  document.documentElement.dataset.appearance = choice;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#12151a" : "#eef0f3");
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    /* private mode */
  }
}

export function installAppearance() {
  applyAppearance(readAppearance());
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const onChange = () => {
    if (readAppearance() === "system") applyAppearance("system");
  };
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}
