"""MCP-style tool interface: named tools with Pydantic input/output schemas and a registry.

This is *not* a Model Context Protocol server. `list_tools()` returns name/description/JSON-schema entries so a
real MCP server could later wrap the registry without changing tool code.
"""
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from pydantic import BaseModel, ValidationError

log = logging.getLogger("tools")


class ToolError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    fn: Callable[[BaseModel], BaseModel]
    destructive: bool = False


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)
    call_log: list[dict] = field(default_factory=list)

    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    def list_tools(self) -> list[dict]:
        return [{"name": t.name, "description": t.description, "destructive": t.destructive,
                 "input_schema": t.input_model.model_json_schema(),
                 "output_schema": t.output_model.model_json_schema()} for t in self.tools.values()]

    def call(self, name: str, args: dict | None = None, *, allow_destructive: bool = False) -> dict:
        tool = self.tools.get(name)
        if not tool:
            raise ToolError("unknown_tool", f"Unknown tool: {name}", 404)
        if tool.destructive and not allow_destructive:  # agents never get this flag
            raise ToolError("permission_denied", f"Tool '{name}' requires explicit user authorisation", 403)
        t0, status = time.perf_counter(), "ok"
        try:
            try:
                parsed = tool.input_model.model_validate(args or {})
            except ValidationError as e:
                raise ToolError("invalid_arguments", "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()), 422)
            return tool.output_model.model_validate(tool.fn(parsed)).model_dump(mode="json")
        except ToolError:
            status = "error"; raise
        finally:
            ms = int((time.perf_counter() - t0) * 1000)
            self.call_log.append({"node": f"tool:{name}", "status": status, "duration_ms": ms, "details": {}})
            log.info("tool_call", extra={"tool": name, "status": status, "duration_ms": ms})
