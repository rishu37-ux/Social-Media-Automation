"use client";

import { useEffect, useRef, useState } from "react";
import { Monogram } from "@/components/app-shell";
import { Icon } from "@/components/icons";
import { authApi } from "@/lib/api";
import { useLocalAuth } from "@/lib/auth";

/** Built-in sign-in: shows the sign-in (or first-run "create admin") screen until someone is signed in. */
export function LocalAuthGate({ children }: { children: React.ReactNode }) {
  const { ready, session } = useLocalAuth();
  if (!ready) return <div className="min-h-screen bg-paper" />;
  if (!session) return <SignInScreen />;
  return <>{children}</>;
}

function SignInScreen() {
  const { signIn } = useLocalAuth();
  const [status, setStatus] = useState<{ needs_first_user: boolean } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [studio, setStudio] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    authApi.status().then(setStatus).catch(() =>
      setLoadError("Can't reach the Social Studio server. Check that it is running, then reload this page."));
  }, []);

  const first = status?.needs_first_user;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      signIn(first ? await authApi.register(email, password, studio.trim() || "My studio") : await authApi.login(email, password));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-paper lg:grid-cols-[1.05fr_1fr]">
      <section className="relative hidden overflow-hidden bg-ink px-14 py-12 text-white lg:flex lg:flex-col">
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(80%_60%_at_10%_0%,#7a1628_0%,transparent_60%),radial-gradient(60%_50%_at_100%_100%,rgba(191,149,80,0.22)_0%,transparent_60%)]" />
        <div className="relative flex items-center gap-3">
          <Monogram />
          <span className="font-display text-lg font-semibold">Social Studio</span>
        </div>
        <div className="relative mt-auto max-w-md">
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-gold-400">Facebook · Instagram · YouTube</p>
          <h1 className="mt-4 font-display text-[44px] font-semibold leading-[1.1]">Your content studio, run by AI agents.</h1>
          <p className="mt-5 text-[15px] leading-relaxed text-white/65">
            Plan, write, produce and publish posts for every page you run, with analytics in one place.
            Nothing goes out without your approval.
          </p>
          <ul className="mt-8 grid gap-3 text-sm text-white/75">
            {["Any AI model: Claude, ChatGPT, Gemini and more", "Free voices and stock footage built in",
              "Funnels, goals and an activity log for every post"].map((x) => (
              <li key={x} className="flex items-center gap-3"><span className="h-1.5 w-1.5 rounded-full bg-gold-400" />{x}</li>
            ))}
          </ul>
        </div>
        <p className="relative mt-12 text-xs text-white/35">Self-hosted. Your keys and data stay on your server.</p>
      </section>

      <section className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <Monogram />
            <span className="font-display text-lg font-semibold text-ink">Social Studio</span>
          </div>
          {loadError ? (
            <p role="alert" className="card p-4 text-sm text-red-700">{loadError}</p>
          ) : !status ? (
            <p className="text-sm text-neutral-500">Loading…</p>
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-5">
              <div>
                <p className="eyebrow">{first ? "Welcome" : "Sign in"}</p>
                <h2 className="title mt-2">{first ? "Create your admin account" : "Welcome back"}</h2>
                <p className="mt-2 text-sm text-neutral-600">
                  {first ? "This is the first account on this portal. It manages keys, settings and the team."
                    : "Sign in to your studio."}
                </p>
              </div>
              <Field label="Email">
                <input className="input py-2.5" type="email" autoComplete="email" required value={email}
                  onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
              </Field>
              <Field label="Password" hint={first ? "At least 8 characters" : undefined}>
                <PasswordInput value={password} onChange={setPassword} autoComplete={first ? "new-password" : "current-password"}
                  minLength={first ? 8 : 1} />
              </Field>
              {first && (
                <Field label="Studio name" hint="You can add more workspaces later">
                  <input className="input py-2.5" value={studio} onChange={(e) => setStudio(e.target.value)} placeholder="My studio" maxLength={80} />
                </Field>
              )}
              {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
              <button type="submit" disabled={busy} className="btn-primary py-2.5">
                {busy ? "Please wait…" : first ? "Create account" : "Sign in"}
                {!busy && <Icon name="arrow" className="h-4 w-4" />}
              </button>
              {!first && <p className="text-xs text-neutral-500">No account? Ask your portal admin to add you under Team.</p>}
            </form>
          )}
        </div>
      </section>
    </div>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="flex items-baseline justify-between text-sm font-medium text-ink">
        {label}{hint && <span className="text-xs font-normal text-neutral-500">{hint}</span>}
      </span>
      {children}
    </label>
  );
}

function PasswordInput({ value, onChange, autoComplete, minLength }: {
  value: string; onChange: (v: string) => void; autoComplete: string; minLength: number;
}) {
  const [show, setShow] = useState(false);
  return (
    <span className="relative block">
      <input className="input py-2.5 pr-16" type={show ? "text" : "password"} autoComplete={autoComplete} required
        minLength={minLength} value={value} onChange={(e) => onChange(e.target.value)} />
      <button type="button" onClick={() => setShow((s) => !s)}
        className="absolute inset-y-0 right-2 my-auto h-7 rounded px-2 text-xs font-medium text-neutral-500 hover:text-ink">
        {show ? "Hide" : "Show"}
      </button>
    </span>
  );
}

/** Account menu in the header: who is signed in, Team, and sign out. */
export function LocalUserMenu() {
  const { session, signOut } = useLocalAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  if (!session) return null;
  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu"
        aria-label={`Account: ${session.email}`}
        className="flex h-8 w-8 items-center justify-center rounded-full bg-ink font-display text-sm font-semibold uppercase text-gold-400 ring-2 ring-white">
        {session.email[0]}
      </button>
      {open && (
        <div role="menu" className="card absolute right-0 top-10 z-50 w-64 overflow-hidden p-1 shadow-lift">
          <div className="px-3 py-2.5">
            <p className="truncate text-sm font-medium text-ink">{session.email}</p>
            <p className="text-xs text-neutral-500">{session.is_admin ? "Portal admin" : "Team member"}</p>
          </div>
          <a role="menuitem" href="/team" className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-neutral-700 hover:bg-neutral-50">
            <Icon name="users" className="h-4 w-4" />Team &amp; password
          </a>
          <button role="menuitem" type="button" onClick={signOut}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-neutral-700 hover:bg-neutral-50">
            <Icon name="logout" className="h-4 w-4" />Sign out
          </button>
        </div>
      )}
    </div>
  );
}
