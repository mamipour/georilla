import { LogIn } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api, ApiError, setCsrf } from "@/api/client";
import { FixtureBanner } from "@/features/shell/Shell";
import { Button } from "@/components/Button";

export function LoginPage() {
  const health = useQuery({
    queryKey: ["health-live"],
    retry: false,
    queryFn: async () => {
      try {
        return await api<{ fixture_mode?: boolean }>("/api/v1/health/live");
      } catch {
        return { fixture_mode: false };
      }
    },
  });
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const me = await api<{ csrf_token: string }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
        headers: { Origin: window.location.origin },
      });
      setCsrf(me.csrf_token);
      navigate("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed");
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center px-4">
      <div className="w-full max-w-[400px]">
      <FixtureBanner show={Boolean(health.data?.fixture_mode)} />
      <form onSubmit={onSubmit} className="panel p-8">
        <div className="mb-8 flex items-center gap-3">
          <span className="brand-mark brand-mark-lg" aria-hidden>
            <img src="/georilla-mark.svg" alt="" width={34} height={44} />
          </span>
          <div className="leading-tight">
            <h1 className="text-[1.75rem] font-medium tracking-[-0.03em]">GeoRilla</h1>
            <p className="mt-1 text-[13px] text-[var(--muted)]">Research workspace</p>
          </div>
        </div>
        <label className="mb-4 block text-[13px] font-medium" htmlFor="username">
          Username
          <input id="username" className="mt-1.5 h-11 w-full rounded-xl border bg-[var(--surface)] px-3" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
        </label>
        <div className="mb-4">
          <label className="block text-[13px] font-medium" htmlFor="password">Password</label>
          <span className="mt-1.5 flex gap-2">
            <input id="password" className="h-11 w-full rounded-xl border bg-[var(--surface)] px-3" type={show ? "text" : "password"} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" />
            <Button type="button" variant="outline" onClick={() => setShow((value) => !value)}>{show ? "Hide" : "Show"}</Button>
          </span>
        </div>
        {error ? <p role="alert" className="mb-3 text-[var(--destructive)]">{error}</p> : null}
        <Button variant="default" className="mt-2 w-full" disabled={!username || !password} type="submit"><LogIn aria-hidden />Sign in</Button>
      </form>
      </div>
    </main>
  );
}
