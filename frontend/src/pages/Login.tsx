import { useState, type FormEvent } from "react";
import { useAuth } from "../hooks/useAuth";
import { ErrorNote } from "../components/ui";

export default function Login() {
  const { signIn } = useAuth();
  const [register, setRegister] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { await signIn(email, password, register); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="flex h-full items-center justify-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-lg border border-line bg-panel p-7">
        <div><h1 className="text-lg font-semibold">{register ? "Create an account" : "Sign in"}</h1>
          <p className="mt-1 text-sm text-muted">Enterprise Document Intelligence</p></div>
        <label className="block text-sm"><span className="mb-1 block text-muted">Email</span>
          <input className="input" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label className="block text-sm"><span className="mb-1 block text-muted">Password</span>
          <input className="input" type="password" required minLength={8} autoComplete={register ? "new-password" : "current-password"}
            value={password} onChange={(e) => setPassword(e.target.value)} />
          {register && <span className="mt-1 block text-xs text-faint">At least 8 characters.</span>}</label>
        {error && <ErrorNote message={error} />}
        <button className="btn-primary w-full" disabled={busy}>{busy ? "Please wait" : register ? "Create account" : "Sign in"}</button>
        <button type="button" className="w-full text-center text-sm text-muted underline hover:text-text"
          onClick={() => { setRegister(!register); setError(null); }}>
          {register ? "I already have an account" : "Create an account"}</button>
      </form>
    </div>
  );
}
