import { ArrowUp, Square } from "lucide-react";
import { type KeyboardEvent } from "react";

export function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  disabled,
  running,
  stopping,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop?: () => void;
  disabled?: boolean;
  running?: boolean;
  stopping?: boolean;
}) {
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!disabled && !running && value.trim()) onSubmit();
    }
  }

  return (
    <form
      className="composer pb-[max(8px,env(safe-area-inset-bottom))]"
      onSubmit={(event) => {
        event.preventDefault();
        if (!disabled && !running && value.trim()) onSubmit();
      }}
    >
      <label className="sr-only" htmlFor="question">Question</label>
      <textarea
        id="question"
        aria-label="Question"
        value={value}
        disabled={disabled}
        placeholder="Ask a question"
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="flex justify-end gap-2 pb-1">
        {running ? (
          <button type="button" className="composer-send" onClick={onStop} disabled={stopping}>
            <Square aria-hidden size={16} fill="currentColor" strokeWidth={0} />
            <span className="sr-only">{stopping ? "Stopping" : "Stop"}</span>
          </button>
        ) : (
          <button type="submit" className="composer-send" disabled={disabled || !value.trim()}>
            <ArrowUp aria-hidden size={16} strokeWidth={2.25} />
            <span className="sr-only">Send</span>
          </button>
        )}
      </div>
    </form>
  );
}
