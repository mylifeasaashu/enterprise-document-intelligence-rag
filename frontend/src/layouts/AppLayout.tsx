import { NavLink, Outlet } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { useAuth } from "../hooks/useAuth";
import { cx } from "../components/ui";

const NAV = [
  ["/", "Dashboard"], ["/documents", "Documents"], ["/chat", "Ask"], ["/analysis", "Analysis"],
  ["/monitor", "Agent monitor"], ["/evaluation", "Evaluation"],
] as const;

export default function AppLayout() {
  const { email, signOut } = useAuth();
  const health = useAsync(() => api.health(), []);
  const mock = health.data?.llm_mode === "mock";
  return (
    <div className="flex h-full">
      <aside className="hidden w-56 shrink-0 flex-col border-r border-line bg-panel px-3 py-5 md:flex">
        <div className="mb-6 px-2"><div className="text-sm font-semibold">Document Intelligence</div>
          <div className="text-xs text-muted">Agentic RAG workspace</div></div>
        <nav className="flex flex-1 flex-col gap-0.5" aria-label="Primary">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cx(
              "rounded-md px-2.5 py-1.5 text-sm transition-colors",
              isActive ? "bg-emerald-dim text-emerald-soft" : "text-muted hover:bg-raised hover:text-text")}>{label}</NavLink>
          ))}
        </nav>
        <div className="border-t border-line px-2 pt-3 text-xs text-muted">
          <div className="truncate" title={email ?? ""}>{email}</div>
          <button onClick={signOut} className="mt-1 text-faint underline hover:text-text">Sign out</button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <nav className="flex gap-1 overflow-x-auto border-b border-line bg-panel px-3 py-2 md:hidden" aria-label="Primary mobile">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cx(
              "whitespace-nowrap rounded-md px-2.5 py-1 text-sm", isActive ? "bg-emerald-dim text-emerald-soft" : "text-muted")}>{label}</NavLink>
          ))}
        </nav>
        {mock && (
          <div className="border-b border-amber/30 bg-amber-dim px-6 py-2 text-xs text-amber">
            Mock mode: no OpenAI key is configured. Answers are extractive and rule-based, and embeddings are lexical hashes. Set OPENAI_API_KEY for real generation.
          </div>
        )}
        <main className="min-h-0 flex-1 overflow-y-auto"><Outlet /></main>
      </div>
    </div>
  );
}
