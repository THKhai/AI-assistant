"""LLM port: one place that turns (role, content) pairs into a DeepSeek call. Swap for Ollama or a fake in tests."""
from __future__ import annotations

from typing import Callable

Chat = Callable[[list[tuple[str, str]]], str]


def deepseek(max_tokens: int | None = None) -> Chat:
    def chat(messages: list[tuple[str, str]]) -> str:
        from llama_index.core.llms import ChatMessage, MessageRole
        from src.core.llm import get_llm
        roles = {"system": MessageRole.SYSTEM, "user": MessageRole.USER, "assistant": MessageRole.ASSISTANT}
        out = get_llm(max_tokens).chat([ChatMessage(role=roles[r], content=c) for r, c in messages])
        return out.message.content
    return chat
