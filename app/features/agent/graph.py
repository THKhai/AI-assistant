"""E1.1: Thurday's tool agent, a LangGraph loop over the butler tools and rag_search.

    START -> agent --(tool calls?)--> tools -> agent ... -> END

`agent` asks the LLM (DeepSeek tool calling, OpenAI-compatible) with the tool schemas; `tools` runs
every requested call for the caller's own user_id and feeds the results back. A failing tool returns
{"error": ...} to the model instead of crashing (E1.5), and `recursion_limit` caps the loop.

Not yet (later steps): confirmation before writes (E1.2), checkpointed threads (E1.3), wiring into
web chat / Telegram (E1.4). Today it runs from the CLI: `python311 main.py agent "..."`.
"""
from __future__ import annotations

import json
from typing import Any, Callable, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.bus import Caller
from app.features.goals import tools as t
from app.features.knowledge import search
from src.core import config as app_config
from src.core.db import get_engine
from src.core.logger import get_logger

log = get_logger(__name__)

MAX_STEPS = 8   # graph steps per turn (each agent or tools pass is one); about 3 tool rounds
SYSTEM = (
    "You are Thurday, the user's personal assistant. You can manage their goals and tasks and search their notes "
    "with the tools. Use a tool whenever the answer depends on their data; never invent ids, numbers or note content. "
    "Today is {today}. Times are local. Reply briefly in the user's language. "
    "When you use rag_search, answer only from the returned notes and cite them as [n]; if nothing fits, say so."
)

# messages are OpenAI chat dicts: {"role": ..., "content": ..., "tool_calls"?: [...], "tool_call_id"?: ...}
ToolChat = Callable[[list[dict], list[dict]], dict]   # (messages, tool schemas) -> assistant message dict


class RagSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="what to look up in the user's notes")


class GoalIdIn(BaseModel):
    goal_id: int


class TaskIdIn(BaseModel):
    task_id: int


class ListTasksIn(BaseModel):
    goal_id: int | None = None
    status: str | None = Field(default=None, description="pending, running or done")


class _None(BaseModel):
    pass


class LogIn(t.LogProgressIn):
    task_id: int


class ExtendIn(t.ExtendTaskIn):
    task_id: int


def _rag_search(caller: Caller, a: RagSearchIn) -> list[dict]:
    user_id, kb = search.scope(caller)   # demo callers only see the shared sample notes
    with Session(get_engine()) as s:
        hits = search.hybrid(s, user_id, kb, a.query)
    return [{"n": i, "title": h.title, "text": h.text} for i, h in enumerate(hits, 1)]


# name -> (description, input model, run(caller, args) -> json-able)
TOOLS: dict[str, tuple[str, type[BaseModel], Callable[[Caller, Any], Any]]] = {
    "list_goals": ("List the user's goals.", _None, lambda c, a: t.list_goals(c.id)),
    "create_goal": ("Create a goal with a deadline and a number of units (chapters, lessons...).",
                    t.CreateGoalIn, lambda c, a: t.create_goal(c.id, a)),
    "get_pace": ("Is the user on track for a goal? Units done and left, pace status.",
                 GoalIdIn, lambda c, a: t.get_pace(c.id, a.goal_id)),
    "list_tasks": ("List the user's tasks, optionally for one goal or one status.",
                   ListTasksIn, lambda c, a: t.list_tasks(c.id, a.goal_id, a.status)),
    "create_task": ("Schedule a task, optionally under a goal.", t.CreateTaskIn, lambda c, a: t.create_task(c.id, a)),
    "start_task": ("Start a task now.", TaskIdIn, lambda c, a: t.start_task(c.id, a.task_id)),
    "log_progress": ("Log minutes and units done on a task.",
                     LogIn, lambda c, a: t.log_progress(c.id, a.task_id, t.LogProgressIn(**a.model_dump(exclude={"task_id"})))),
    "extend_task": ("Give a running task more minutes.",
                    ExtendIn, lambda c, a: t.extend_task(c.id, a.task_id, t.ExtendTaskIn(minutes=a.minutes))),
    "mark_done": ("Mark a task done.", TaskIdIn, lambda c, a: t.mark_done(c.id, a.task_id)),
    "rag_search": ("Search the user's notes; returns numbered passages to cite.", RagSearchIn, _rag_search),
}


def schemas() -> list[dict]:
    return [{"type": "function", "function": {"name": name, "description": desc,
                                              "parameters": model.model_json_schema()}}
            for name, (desc, model, _) in TOOLS.items()]


def _jsonable(out: Any) -> Any:
    if isinstance(out, BaseModel):
        return out.model_dump(mode="json")
    if isinstance(out, list):
        return [_jsonable(x) for x in out]
    return out


def run_tool(caller: Caller, name: str, raw_args: str) -> dict:
    """One tool call. Every failure becomes {"error": ...} so the model can recover or explain."""
    if name not in TOOLS:
        return {"error": f"unknown tool {name}"}
    _, model, fn = TOOLS[name]
    try:
        args = model.model_validate(json.loads(raw_args or "{}"))
        return {"result": _jsonable(fn(caller, args))}
    except Exception as exc:   # bad args, not found, wrong state: all go back to the model
        log.info("agent tool %s failed: %s", name, exc)
        return {"error": f"{type(exc).__name__}: {exc}"}


class State(TypedDict):
    messages: list[dict]


def _agent(state: State, config: RunnableConfig) -> dict:
    reply = config["configurable"]["chat"](state["messages"], schemas())
    return {"messages": state["messages"] + [reply]}


def _tools(state: State, config: RunnableConfig) -> dict:
    caller: Caller = config["configurable"]["caller"]
    results = [{"role": "tool", "tool_call_id": call["id"],
                "content": json.dumps(run_tool(caller, call["function"]["name"], call["function"]["arguments"]),
                                      ensure_ascii=False)}
               for call in state["messages"][-1]["tool_calls"]]
    return {"messages": state["messages"] + results}


def _next(state: State) -> str:
    return "tools" if state["messages"][-1].get("tool_calls") else END


def _build():
    g = StateGraph(State)
    g.add_node("agent", _agent)
    g.add_node("tools", _tools)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", _next, ["tools", END])
    g.add_edge("tools", "agent")
    return g.compile()


GRAPH = _build()


def run(caller: Caller, text: str, chat: ToolChat, today: str) -> dict:
    """One turn. Returns {"answer", "tools": [names called in order]}."""
    messages = [{"role": "system", "content": SYSTEM.format(today=today)}, {"role": "user", "content": text}]
    try:
        out = GRAPH.invoke({"messages": messages},
                           {"configurable": {"chat": chat, "caller": caller}, "recursion_limit": MAX_STEPS})
    except GraphRecursionError:
        return {"answer": "That took too many steps, so I stopped. Try a smaller request.", "tools": []}
    used = [c["function"]["name"] for m in out["messages"] if m.get("tool_calls") for c in m["tool_calls"]]
    return {"answer": out["messages"][-1].get("content") or "", "tools": used}


def deepseek(max_tokens: int | None = None) -> ToolChat:
    """Real tool-calling client. llama-index's wrapper hides tool_calls, so this uses the openai SDK directly."""
    from openai import OpenAI
    client = OpenAI(api_key=app_config.DEEPSEEK_API_KEY, base_url=app_config.DEEPSEEK_BASE_URL)

    def chat(messages: list[dict], tools: list[dict]) -> dict:
        msg = client.chat.completions.create(model=app_config.DEEPSEEK_MODEL, messages=messages, tools=tools,
                                             max_tokens=max_tokens).choices[0].message
        out: dict = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            out["tool_calls"] = [{"id": c.id, "type": "function",
                                  "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                 for c in msg.tool_calls]
        return out
    return chat
