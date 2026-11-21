import { useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { useIdentity } from "../lib/identity";
import { Button, ErrorNote } from "./ui";

/** Wraps a signed human action: requires the operator identity, posts, shows the backend's rule errors. */
export function useAction() {
  const { actor } = useIdentity();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const run = async (path: string, body: Record<string, unknown>, okMsg: string, after?: () => void) => {
    setError(null);
    setDone(null);
    if (!actor || actor.trim().length < 2) {
      setError("Enter your name in the top bar first. Every human action is signed and audited.");
      return false;
    }
    setBusy(true);
    try {
      await api.post(path, { actor: actor.trim(), ...body });
      setDone(okMsg);
      after?.();
      return true;
    } catch (e: any) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { run, busy, error, done, actor };
}

export function ActionFeedback({ error, done }: { error: string | null; done: string | null }) {
  return (
    <div className="mt-2 space-y-2">
      <ErrorNote error={error} />
      {done && <div className="rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-sm text-ok">{done}</div>}
    </div>
  );
}

export function SignedBy({ children }: { children?: ReactNode }) {
  const { actor } = useIdentity();
  return (
    <div className="text-xs text-fg-faint">
      Signed as <span className={actor ? "text-fg" : "text-warn"}>{actor || "— set your name in the top bar —"}</span>
      {children}
    </div>
  );
}

export { Button };
