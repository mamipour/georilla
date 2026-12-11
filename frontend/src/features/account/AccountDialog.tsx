import { KeyRound, X } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "@/api/client";
import { buttonVariants, Button } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";

/** Your own sign-in, which belongs to you and not to any one project, so it opens from the side rail on every page. */
export function AccountDialog({ open, onClose, returnTo }: {
  open: boolean;
  onClose: () => void;
  /** Where focus goes on close: the account button. The menu item that opened the dialog is gone by then. */
  returnTo?: HTMLElement | null;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      labelledBy="account-dialog-title"
      className="relative grid max-w-[480px] gap-4 p-6"
      onCloseAutoFocus={(event) => {
        if (returnTo?.isConnected) {
          event.preventDefault();
          returnTo.focus();
        }
      }}
    >
      <DialogTitle id="account-dialog-title" className="text-base font-semibold">Account</DialogTitle>
      <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain absolute top-5 right-5" })} aria-label="Close"><X aria-hidden /></DialogClose>
      <h2 className="text-sm font-medium">Password</h2>
      <PasswordForm />
    </Dialog>
  );
}

function PasswordForm() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const change = useMutation({
    mutationFn: () =>
      api("/api/v1/auth/password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setError("");
      setMessage("Password changed. Other sessions were signed out.");
    },
    onError: (err) => {
      setMessage("");
      setError(err instanceof ApiError ? err.message : "Could not change the password");
    },
  });
  return (
    <form
      className="grid gap-4"
      aria-label="Change password"
      onSubmit={(event) => {
        event.preventDefault();
        change.mutate();
      }}
    >
      <label className="text-[13px] font-medium" htmlFor="current-password">
        Current password
        <input id="current-password" type="password" autoComplete="current-password" className={INPUT} value={current} onChange={(e) => setCurrent(e.target.value)} />
      </label>
      <label className="text-[13px] font-medium" htmlFor="new-password">
        New password (12 characters or more)
        <input id="new-password" type="password" autoComplete="new-password" className={INPUT} value={next} onChange={(e) => setNext(e.target.value)} />
      </label>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      <div className="flex items-center gap-3">
        <Button type="submit" variant="default" disabled={!current || next.length < 12 || change.isPending}><KeyRound aria-hidden />Change password</Button>
        <span className="muted text-sm" role="status">{message}</span>
      </div>
    </form>
  );
}
