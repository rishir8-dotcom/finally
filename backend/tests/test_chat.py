"""Chat flow: mock parsing, auto-execution, failure paths, and the Anthropic adapter."""

from types import SimpleNamespace

import pytest

from app.llm import AnthropicLLM, ChatResponse, LLMError, mock_response
from app.llm.chat import history_to_messages
from app.llm.client import (
    MAX_TOKENS,
    MOCK_ACTION_MESSAGE,
    MOCK_HELLO_MESSAGE,
    MODEL,
    NOT_CONFIGURED_MESSAGE,
    LLMNotConfiguredError,
)

# -- mock parser -----------------------------------------------------------------------


def test_mock_hello():
    r = mock_response("How is my portfolio?")
    assert r.message == MOCK_HELLO_MESSAGE
    assert r.trades == [] and r.watchlist_changes == []


def test_mock_commands_case_insensitive_and_ordered():
    r = mock_response("BUY 5 aapl, then Sell 2.5 tsla; add pypl and unwatch NFLX, watch V, remove jpm")
    assert r.message == MOCK_ACTION_MESSAGE
    assert [(t.side, t.quantity, t.ticker) for t in r.trades] == [
        ("buy", 5.0, "AAPL"), ("sell", 2.5, "TSLA"),
    ]
    assert [(c.action, c.ticker) for c in r.watchlist_changes] == [
        ("add", "PYPL"), ("remove", "NFLX"), ("add", "V"), ("remove", "JPM"),
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("buy 2 shares in JPM", ("buy", 2.0, "JPM")),
        ("buy 2 shares of JPM", ("buy", 2.0, "JPM")),
        ("Sell 1 share of aapl", ("sell", 1.0, "AAPL")),
        ("buy 3 of MSFT", ("buy", 3.0, "MSFT")),
        ("buy 4 NVDA", ("buy", 4.0, "NVDA")),
    ],
)
def test_mock_skips_filler_between_qty_and_ticker(text, expected):
    (t,) = mock_response(text).trades
    assert (t.side, t.quantity, t.ticker) == expected


def test_mock_filler_alone_is_not_a_ticker():
    r = mock_response("buy 2 shares")
    assert r.trades == [] and r.message == MOCK_HELLO_MESSAGE


# -- fake LLM clients ------------------------------------------------------------------


class FakeLLM:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    async def respond(self, system, messages):
        self.calls.append((system, messages))
        if self.error:
            raise self.error
        return self.response


def test_mock_mode_end_to_end(client):
    r = client.post("/api/chat", json={"message": "buy 2 AAPL and add PYPL"})
    msg = r.json()["message"]
    assert msg["content"] == MOCK_ACTION_MESSAGE
    trade, wl = msg["actions"]
    assert trade == {
        "type": "trade", "ticker": "AAPL", "side": "buy", "quantity": 2.0,
        "status": "success", "detail": None, "price": trade["price"],
    }
    assert trade["price"] > 0
    assert wl == {"type": "watchlist", "ticker": "PYPL", "action": "add",
                  "status": "success", "detail": None}
    assert client.get("/api/portfolio").json()["positions"][0]["ticker"] == "AAPL"
    assert "PYPL" in [w["ticker"] for w in client.get("/api/watchlist").json()["watchlist"]]


def test_partial_failure_stops_at_first_failed_trade(make_client):
    llm = FakeLLM(ChatResponse(
        message="Doing it.",
        trades=[
            {"ticker": "AAPL", "side": "buy", "quantity": 1},
            {"ticker": "MSFT", "side": "sell", "quantity": 5},       # fails: none held
            {"ticker": "GOOGL", "side": "buy", "quantity": 1},       # not attempted
        ],
        watchlist_changes=[{"ticker": "AAPL", "action": "add"},      # fails: present
                           {"ticker": "PYPL", "action": "add"}],     # still runs
    ))
    client = make_client(llm)
    msg = client.post("/api/chat", json={"message": "go"}).json()["message"]
    statuses = [(a["ticker"], a["status"]) for a in msg["actions"]]
    assert statuses == [("AAPL", "success"), ("MSFT", "failed"), ("GOOGL", "not_attempted"),
                        ("AAPL", "failed"), ("PYPL", "success")]
    assert "Insufficient shares" in msg["actions"][1]["detail"]
    assert msg["actions"][2]["price"] is None
    tickers = [p["ticker"] for p in client.get("/api/portfolio").json()["positions"]]
    assert tickers == ["AAPL"]


def test_llm_failure_is_graceful_and_executes_nothing(make_client):
    client = make_client(FakeLLM(error=LLMError("the AI service is rate limited")))
    r = client.post("/api/chat", json={"message": "buy 10 AAPL"})
    assert r.status_code == 200
    msg = r.json()["message"]
    assert msg["role"] == "assistant" and msg["actions"] == []
    assert "rate limited" in msg["content"]
    assert client.get("/api/portfolio").json()["positions"] == []
    # both messages persisted so the conversation stays coherent
    assert [m["role"] for m in client.get("/api/chat").json()["messages"]] == ["user", "assistant"]


def test_context_and_history_sent_to_llm(make_client):
    llm = FakeLLM(ChatResponse(message="ok", trades=[{"ticker": "AAPL", "side": "buy", "quantity": 1}]))
    client = make_client(llm)
    client.post("/api/chat", json={"message": "first"})
    client.post("/api/chat", json={"message": "second"})
    system, messages = llm.calls[-1]
    assert "FinAlly" in system and '"cash_balance"' in system and '"AAPL"' in system
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "second"
    assert "[Execution results]" in messages[1]["content"]
    assert '"success"' in messages[1]["content"]


def test_history_to_messages_drops_leading_assistant():
    hist = [{"role": "assistant", "content": "x", "actions": None},
            {"role": "user", "content": "y", "actions": None}]
    assert history_to_messages(hist) == [{"role": "user", "content": "y"}]


# -- Anthropic adapter with a fake SDK client -----------------------------------------


class FakeMessages:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.kwargs = result, error, None

    async def parse(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.result


def adapter(result=None, error=None):
    messages = FakeMessages(result, error)
    return AnthropicLLM(client=SimpleNamespace(messages=messages)), messages


async def test_anthropic_success_and_request_params():
    parsed = ChatResponse(message="hi")
    llm, fake = adapter(SimpleNamespace(stop_reason="end_turn", parsed_output=parsed))
    out = await llm.respond("sys", [{"role": "user", "content": "hello"}])
    assert out is parsed
    kw = fake.kwargs
    assert kw["model"] == MODEL == "claude-sonnet-5-5"
    assert kw["max_tokens"] == MAX_TOKENS
    assert kw["output_format"] is ChatResponse
    assert kw["output_config"] == {"effort": "low"}
    assert kw["system"] == "sys"
    for banned in ("thinking", "temperature", "top_p", "top_k"):
        assert banned not in kw


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
async def test_anthropic_bad_stop_reason_is_failure(stop_reason):
    llm, _ = adapter(SimpleNamespace(stop_reason=stop_reason, parsed_output=ChatResponse(message="x")))
    with pytest.raises(LLMError):
        await llm.respond("sys", [])


async def test_anthropic_malformed_output_is_failure():
    llm, _ = adapter(SimpleNamespace(stop_reason="end_turn", parsed_output=None))
    with pytest.raises(LLMError):
        await llm.respond("sys", [])


async def test_missing_credentials_gives_setup_message(make_client):
    sdk_error = TypeError(
        '"Could not resolve authentication method. Expected one of api_key, auth_token, '
        'or credentials to be set."'
    )
    llm, _ = adapter(error=sdk_error)
    with pytest.raises(LLMNotConfiguredError):
        await llm.respond("sys", [])

    client = make_client(llm)
    msg = client.post("/api/chat", json={"message": "buy 1 AAPL"}).json()["message"]
    assert msg["content"] == NOT_CONFIGURED_MESSAGE
    assert "ANTHROPIC_API_KEY" in msg["content"] and "LLM_MOCK=true" in msg["content"]
    assert msg["actions"] == []
    assert client.get("/api/portfolio").json()["positions"] == []


async def test_unrelated_type_error_is_generic_failure():
    llm, _ = adapter(error=TypeError("unsupported operand"))
    with pytest.raises(LLMError) as e:
        await llm.respond("sys", [])
    assert not isinstance(e.value, LLMNotConfiguredError)


async def test_anthropic_exception_is_failure():
    llm, _ = adapter(error=ValueError("could not parse JSON"))
    with pytest.raises(LLMError):
        await llm.respond("sys", [])
