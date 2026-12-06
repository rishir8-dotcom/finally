"""LLM chat integration (PLAN.md §9)."""

import os

from .chat import handle_chat
from .client import AnthropicLLM, LLMClient, LLMError, MockLLM, mock_response
from .schemas import ChatResponse, TradeInstruction, WatchlistChange


def create_llm_client(env=None) -> LLMClient:
    env = os.environ if env is None else env
    if env.get("LLM_MOCK", "").strip().lower() in {"1", "true", "yes"}:
        return MockLLM()
    return AnthropicLLM()


__all__ = [
    "AnthropicLLM",
    "ChatResponse",
    "LLMClient",
    "LLMError",
    "MockLLM",
    "TradeInstruction",
    "WatchlistChange",
    "create_llm_client",
    "handle_chat",
    "mock_response",
]
