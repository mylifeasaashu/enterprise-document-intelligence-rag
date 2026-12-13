import uuid
from langgraph.graph import END, StateGraph

from app.agents.nodes_answer import make_fallback, make_generate, make_respond, make_verify
from app.agents.nodes_query import make_plan, make_understand
from app.agents.nodes_retrieval import make_evaluate, make_retrieve
from app.agents.state import AgentDeps, AgentState


def build_graph(d: AgentDeps):
    s = d.settings
    g = StateGraph(AgentState)
    for name, fn in [("understand", make_understand(d)), ("plan", make_plan(d)), ("retrieve", make_retrieve(d)),
                     ("evaluate", make_evaluate(d)), ("generate", make_generate(d)), ("verify", make_verify(d)),
                     ("fallback", make_fallback(d)), ("respond", make_respond(d))]:
        g.add_node(name, fn)

    def guard(nxt):  # any node error short-circuits to the fallback branch
        return lambda st: "fallback" if st.get("error") else nxt

    def after_evaluate(st):
        if st.get("error"):
            return "fallback"
        if st["sufficient"]:
            return "generate"
        return "retrieve" if st["retrieval_attempts"] <= s.max_retrieval_retries else "fallback"

    def after_generate(st):
        return "fallback" if st.get("error") else "respond" if st["raw_answer"].startswith("INSUFFICIENT") else "verify"

    def after_verify(st):
        if st.get("error"):
            return "fallback"
        if st["verification"]["score"] >= s.groundedness_threshold:
            return "respond"
        return "generate" if st["regen_count"] < s.max_regenerations else "fallback"

    g.set_entry_point("understand")
    g.add_conditional_edges("understand", guard("plan"), {"plan": "plan", "fallback": "fallback"})
    g.add_conditional_edges("plan", guard("retrieve"), {"retrieve": "retrieve", "fallback": "fallback"})
    g.add_conditional_edges("retrieve", guard("evaluate"), {"evaluate": "evaluate", "fallback": "fallback"})
    g.add_conditional_edges("evaluate", after_evaluate, {"generate": "generate", "retrieve": "retrieve", "fallback": "fallback"})
    g.add_conditional_edges("generate", after_generate, {"verify": "verify", "respond": "respond", "fallback": "fallback"})
    g.add_conditional_edges("verify", after_verify, {"respond": "respond", "generate": "generate", "fallback": "fallback"})
    g.add_edge("fallback", "respond"); g.add_edge("respond", END)
    return g.compile()


class AgentRunner:
    def __init__(self, deps: AgentDeps):
        self.graph = build_graph(deps)

    def stream(self, query: str, history: list[dict] | None = None, filters: dict | None = None):
        """Yield {"type": "stage", "step": ...} per node, then {"type": "final", "result": ...}."""
        trace, final = [], None
        init = {"query": query, "history": history or [], "filters": filters, "trace": []}
        for upd in self.graph.stream(init, {"recursion_limit": 30}, stream_mode="updates"):
            for _node, delta in upd.items():
                steps = delta.get("trace", [])
                trace.extend(steps)
                final = delta.get("final", final)
                if steps:
                    yield {"type": "stage", "step": steps[0]}
        yield {"type": "final", "result": {**final, "trace": trace}}

    def run(self, query: str, history: list[dict] | None = None, filters: dict | None = None) -> dict:
        *_, last = self.stream(query, history, filters)
        return {**last["result"], "trace_id": uuid.uuid4().hex}
