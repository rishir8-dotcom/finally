"""LLM clients: the real Anthropic client and the deterministic mock (LLM_MOCK=true).

Both implement `async respond(system, messages) -> ChatResponse` and raise
`LLMError` on any failure, so the chat flow has a single failure path.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Protocol

import anthropic

from .schemas import ChatResponse, TradeInstruction, WatchlistChange

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 16000


class LLMError(Exception):
    """The LLM call failed or produced no usable structured output."""


class LLMNotConfiguredError(LLMError):
    """No usable credentials. str(e) is the complete user-facing message."""


NOT_CONFIGURED_MESSAGE = (
    "AI chat is not configured: set ANTHROPIC_API_KEY in .env (or LLM_MOCK=true for mock "
    "responses), then restart. No trades or watchlist changes were made."
)
INVALID_KEY_MESSAGE = (
    "AI chat could not authenticate: check ANTHROPIC_API_KEY in .env, then restart. "
    "No trades or watchlist changes were made."
)


class LLMClient(Protocol):
    async def respond(self, system: str, messages: list[dict[str, Any]]) -> ChatResponse: ...


class AnthropicLLM:
    """Claude Sonnet 5.5 via the official SDK, structured output via messages.parse."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = anthropic.AsyncAnthropic()
        return self._client

    async def respond(self, system: str, messages: list[dict[str, Any]]) -> ChatResponse:
        try:
            response = await self._get_client().messages.parse(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=messages,
                output_format=ChatResponse,
                output_config={"effort": "low"},
            )
        except anthropic.AuthenticationError as e:
            raise LLMNotConfiguredError(INVALID_KEY_MESSAGE) from e
        except anthropic.APIConnectionError as e:
            raise LLMError(f"could not reach the AI service ({type(e).__name__})") from e
        except TypeError as e:
            # The SDK raises TypeError("Could not resolve authentication method ...") when no
            # API key / auth token / `ant auth login` profile is available.
            if "authentication" in str(e).lower():
                raise LLMNotConfiguredError(NOT_CONFIGURED_MESSAGE) from e
            raise LLMError(f"unexpected AI error ({type(e).__name__})") from e
        except anthropic.RateLimitError as e:
            raise LLMError("the AI service is rate limited") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"the AI service returned an error ({e.status_code})") from e
        except Exception as e:  # parse/validation failures, missing credentials, ...
            raise LLMError(f"unexpected AI error ({type(e).__name__})") from e

        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMError(f"the AI response was incomplete ({response.stop_reason})")
        parsed = getattr(response, "parsed_output", None)
        if not isinstance(parsed, ChatResponse):
            raise LLMError("the AI response did not match the expected format")
        return parsed


_COMMAND_RE = re.compile(
    r"\b(?:(?P<side>buy|sell)\s+(?P<qty>\d+(?:\.\d+)?)\s+(?:(?:shares?|of|in)\s+)*"
    r"(?!(?:shares?|of|in)\b)(?P<tticker>[A-Za-z][A-Za-z0-9.\-]*)"  # filler is never a ticker
    r"|(?P<wl>add|watch|unwatch|remove)\s+(?P<wticker>[A-Za-z][A-Za-z0-9.\-]*))",
    re.IGNORECASE,
)

MOCK_ACTION_MESSAGE = "Mock: executing your request."
MOCK_HELLO_MESSAGE = "Mock: hello! I am FinAlly, your AI trading assistant."


def mock_response(user_message: str) -> ChatResponse:
    """Deterministic parse of `buy 5 AAPL`, `sell 2 TSLA`, `add PYPL`, `remove NFLX`, ..."""
    trades: list[TradeInstruction] = []
    changes: list[WatchlistChange] = []
    for m in _COMMAND_RE.finditer(user_message):
        if m.group("side"):
            trades.append(
                TradeInstruction(
                    ticker=m.group("tticker").upper(),
                    side=m.group("side").lower(),
                    quantity=float(m.group("qty")),
                )
            )
        else:
            verb = m.group("wl").lower()
            changes.append(
                WatchlistChange(
                    ticker=m.group("wticker").upper(),
                    action="add" if verb in ("add", "watch") else "remove",
                )
            )
    matched = bool(trades or changes)
    return ChatResponse(
        message=MOCK_ACTION_MESSAGE if matched else MOCK_HELLO_MESSAGE,
        trades=trades,
        watchlist_changes=changes,
    )


class MockLLM:
    """LLM_MOCK=true: parses the latest user message; never calls the network."""

    async def respond(self, system: str, messages: list[dict[str, Any]]) -> ChatResponse:
        last_user = next((m for m in reversed(messages) if m["role"] == "user"), None)
        text = last_user["content"] if last_user else ""
        if isinstance(text, list):  # content blocks
            text = " ".join(b.get("text", "") for b in text if isinstance(b, dict))
        return mock_response(text)
