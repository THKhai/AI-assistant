"""E1.1: the tool agent loop. A scripted fake LLM stands in for DeepSeek tool calling."""
import json
from datetime import date, timedelta

from app.bus import Caller
from app.features.agent import graph
from app.features.goals import tools as t
from app.features.knowledge.commands import IngestNote
from tests.test_knowledge import AC_NOTE, kb  # noqa: F401  (fixture: temp Chroma + fake embeddings)


def call(name: str, args: dict, cid: str = "c1") -> dict:
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def scripted(*replies):
    """Fake ToolChat: returns the replies in order and records what it was shown."""
    seen = []

    def chat(messages, tools):
        seen.append([dict(m) for m in messages])
        return replies[len(seen) - 1]
    return chat, seen


def tool_results(messages):
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


def test_schemas_cover_butler_tools_and_rag_search():
    names = {s["function"]["name"] for s in graph.schemas()}
    assert {"create_goal", "create_task", "start_task", "log_progress", "extend_task",
            "mark_done", "get_pace", "rag_search"} <= names
    assert all(s["function"]["parameters"]["type"] == "object" for s in graph.schemas())


def test_agent_calls_get_pace_on_own_goal_and_answers(alice):
    goal = t.create_goal(alice, t.CreateGoalIn(title="Read DDIA", deadline=date.today() + timedelta(days=10), total_units=12))
    chat, seen = scripted(
        {"role": "assistant", "content": "", "tool_calls": [call("get_pace", {"goal_id": goal.id})]},
        {"role": "assistant", "content": "You are on track."},
    )
    out = graph.run(Caller(alice, "member"), "am I on track with DDIA?", chat, "2026-12-26")
    assert out == {"answer": "You are on track.", "tools": ["get_pace"]}
    [res] = tool_results(seen[1])
    assert res["result"]["units_left"] == 12 and res["result"]["status"] in {"on_track", "behind"}


def test_tools_only_touch_the_callers_data(alice, bob):
    goal = t.create_goal(alice, t.CreateGoalIn(title="alice only", deadline=date.today() + timedelta(days=5), total_units=3))
    chat, seen = scripted(
        {"role": "assistant", "content": "", "tool_calls": [call("get_pace", {"goal_id": goal.id})]},
        {"role": "assistant", "content": "Not found."},
    )
    graph.run(Caller(bob, "member"), "pace of goal?", chat, "2026-12-26")
    [res] = tool_results(seen[1])
    assert "error" in res and "result" not in res


def test_write_tools_chain_in_one_turn(alice):
    chat, _ = scripted(
        {"role": "assistant", "content": "", "tool_calls": [
            call("create_task", {"title": "Chapter 3", "est_minutes": 45}, "a")]},
        {"role": "assistant", "content": "", "tool_calls": [call("start_task", {"task_id": 1}, "b")]},
        {"role": "assistant", "content": "Started Chapter 3."},
    )
    out = graph.run(Caller(alice, "member"), "add chapter 3 for 45 min and start it", chat, "2026-12-26")
    assert out["tools"] == ["create_task", "start_task"]
    assert [x.status for x in t.list_tasks(alice)] == ["running"]


def test_bad_args_and_unknown_tool_go_back_to_the_model(alice):
    chat, seen = scripted(
        {"role": "assistant", "content": "", "tool_calls": [
            call("create_task", {"title": "", "est_minutes": -5}, "a"), call("drop_tables", {}, "b"),
            {"id": "c", "type": "function", "function": {"name": "list_goals", "arguments": "{not json"}}]},
        {"role": "assistant", "content": "Sorry, I could not do that."},
    )
    out = graph.run(Caller(alice, "member"), "do things", chat, "2026-12-26")
    assert out["answer"] == "Sorry, I could not do that."
    assert all("error" in r for r in tool_results(seen[1]))
    assert t.list_tasks(alice) == []


def test_loop_is_capped(alice):
    def chat(messages, tools):   # a model that never stops calling tools
        return {"role": "assistant", "content": "", "tool_calls": [call("list_goals", {}, f"c{len(messages)}")]}
    out = graph.run(Caller(alice, "member"), "loop", chat, "2026-12-26")
    assert "too many steps" in out["answer"]


def test_rag_search_returns_own_notes_numbered(kb, alice, bob):  # noqa: F811
    run, _ = kb
    run(IngestNote(title=AC_NOTE[0], text=AC_NOTE[1]), Caller(alice, "admin"))
    script = (
        {"role": "assistant", "content": "", "tool_calls": [call("rag_search", {"query": "error code E5 outdoor fan"})]},
        {"role": "assistant", "content": "E5 means the outdoor fan is blocked [1]."},
    )
    chat, seen = scripted(*script)
    graph.run(Caller(alice, "member"), "what is E5?", chat, "2026-12-26")
    [res] = tool_results(seen[1])
    assert res["result"][0]["n"] == 1 and "outdoor fan" in res["result"][0]["text"]

    chat, seen = scripted(*script)   # bob cannot see alice's note
    graph.run(Caller(bob, "member"), "what is E5?", chat, "2026-12-26")
    assert tool_results(seen[1]) == [{"result": []}]
