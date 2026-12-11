/** Remember whether the last input was a pointer or the keyboard, on <html data-input>.
 *  Menus and dialogs hand focus back to the control that opened them. Chrome then shows the
 *  keyboard focus ring even after a mouse click; the stylesheet hides it while data-input="pointer". */
export function trackInputModality() {
  const root = document.documentElement;
  const set = (value: "pointer" | "keyboard") => {
    if (root.dataset.input !== value) root.dataset.input = value;
  };
  window.addEventListener("pointerdown", () => set("pointer"), true);
  window.addEventListener("keydown", (event) => {
    // Escape only closes things, so it keeps whatever opened them: a menu opened by mouse and
    // closed with Escape shows no ring, one opened from the keyboard still does.
    if (event.key === "Escape" || event.metaKey || event.ctrlKey || event.altKey) return;
    set("keyboard");
  }, true);
}
