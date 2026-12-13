from app.agents import prompts
from app.agents.state import AgentDeps, AgentState
from app.agents.tracing import traced
from app.rag.llm import parse_json
from app.rag.text_utils import content_tokens

ALLOWED_TOOLS = {"search_documents"}


def make_understand(d: AgentDeps):
    @traced("query_understanding")
    def node(state: AgentState):
        q, hist = state["query"], state.get("history", [])[-6:]
        user = f"History: {hist}\nQuestion: {q}"
        data = parse_json(d.llm.complete("understand", prompts.UNDERSTAND, user, {"query": q, "history": hist})) or {}
        rewritten = (data.get("rewritten_query") or q).strip()
        return {"intent": data.get("intent", "qa"), "rewritten_query": rewritten,
                "keywords": data.get("keywords") or content_tokens(rewritten),
                "entities": data.get("entities", []), "retrieval_attempts": 0, "regen_count": 0,
                "_details": {"intent": data.get("intent", "qa"), "rewritten_query": rewritten}}
    return node


def make_plan(d: AgentDeps):
    @traced("planning")
    def node(state: AgentState):
        # The planner sees only the user's query, never retrieved text, so documents cannot steer tool use.
        q = state["rewritten_query"]
        data = parse_json(d.llm.complete("plan", prompts.PLAN, q, {"query": q})) or {}
        subs = [s for s in data.get("subquestions", []) if isinstance(s, str) and s.strip()][:3] or [q]
        tools = [t for t in data.get("tools", ["search_documents"]) if t in ALLOWED_TOOLS] or ["search_documents"]
        return {"subquestions": [s for s in subs if s != q], "_details": {"subquestions": subs, "tools": tools}}
    return node
