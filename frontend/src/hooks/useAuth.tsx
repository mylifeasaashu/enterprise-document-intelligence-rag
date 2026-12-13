import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, tokenStore } from "../services/api";

interface AuthValue {
  email: string | null; authed: boolean;
  signIn: (email: string, password: string, register: boolean) => Promise<void>;
  signOut: () => void;
}
const Ctx = createContext<AuthValue | null>(null);
const EMAIL_KEY = "edi_email";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(tokenStore.get());
  const [email, setEmail] = useState<string | null>(localStorage.getItem(EMAIL_KEY));

  const signOut = useCallback(() => { tokenStore.clear(); localStorage.removeItem(EMAIL_KEY); setToken(null); setEmail(null); }, []);
  const signIn = useCallback(async (e: string, p: string, register: boolean) => {
    const r = register ? await api.register(e, p) : await api.login(e, p);
    tokenStore.set(r.access_token); localStorage.setItem(EMAIL_KEY, r.email); setToken(r.access_token); setEmail(r.email);
  }, []);

  useEffect(() => {
    window.addEventListener("edi:unauthorized", signOut);
    return () => window.removeEventListener("edi:unauthorized", signOut);
  }, [signOut]);

  const value = useMemo(() => ({ email, authed: !!token, signIn, signOut }), [email, token, signIn, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
