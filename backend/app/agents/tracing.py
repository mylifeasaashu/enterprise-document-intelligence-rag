import logging, time
from functools import wraps

log = logging.getLogger("agent")


def traced(name: str):
    """Wrap a node: time it, record a trace step, and convert exceptions into an `error` state flag."""
    def deco(fn):
        @wraps(fn)
        def wrapper(state):
            t0 = time.perf_counter()
            try:
                out = dict(fn(state)); status = "ok"
            except Exception as e:  # log the type only: messages can echo document/prompt content
                out, status = {"error": f"{name} failed: {type(e).__name__}"}, "error"
            details, event = out.pop("_details", {}), out.pop("_event", None)
            step = {"node": name, "status": status, "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "details": details}
            if event:
                step["event"] = event
            log.info("agent_step", extra={"node": name, "status": status, "duration_ms": step["duration_ms"],
                                          "event_type": event})
            out["trace"] = [step]
            return out
        return wrapper
    return deco
