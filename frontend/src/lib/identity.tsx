import { createContext, useContext, useState, type ReactNode } from "react";

/** Operator identity used to sign human actions. Self-declared (no authentication in this prototype). */
type Ctx = { actor: string; setActor: (s: string) => void };
const IdCtx = createContext<Ctx>({ actor: "", setActor: () => undefined });
const KEY = "pdm.actor";

export function IdentityProvider({ children }: { children: ReactNode }) {
  const [actor, set] = useState<string>(() => {
    try {
      return localStorage.getItem(KEY) ?? "";
    } catch {
      return "";
    }
  });
  const setActor = (s: string) => {
    set(s);
    try {
      localStorage.setItem(KEY, s);
    } catch {
      /* storage unavailable */
    }
  };
  return <IdCtx.Provider value={{ actor, setActor }}>{children}</IdCtx.Provider>;
}

export const useIdentity = () => useContext(IdCtx);
