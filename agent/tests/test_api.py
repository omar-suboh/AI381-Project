import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from fakes import CUSTOMER, LLMError, ScriptedLLM, churn_tool, reply, tool_call  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def fake_backends():
    original = (app.state.llm, app.state.tools)
    yield
    app.state.llm, app.state.tools = original


def use(llm, tool=None):
    app.state.llm = llm
    app.state.tools = [tool or churn_tool()]


def test_chat_end_to_end_with_tool():
    use(ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply("80% churn risk.")))
    response = client.post("/chat", json={"message": "Will this customer churn?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "80% churn risk."
    assert body["tool_calls"][0]["name"] == "predict_churn"
    assert body["tool_calls"][0]["result"]["probability"] == 0.8
    assert body["usage"] == {"prompt_tokens": 100, "completion_tokens": 20}
    assert body["model"] == "fake-llm"
    assert response.headers["content-type"] == "application/json; charset=utf-8"


def test_chat_blocks_oversized_input():
    use(ScriptedLLM())
    response = client.post("/chat", json={"message": "x" * 5000})
    assert response.status_code == 400
    assert response.json()["detail"] == "input_too_long"


def test_chat_rejects_empty_body():
    assert client.post("/chat", json={}).status_code == 422


def test_chat_returns_503_when_llm_down():
    use(ScriptedLLM(LLMError("connection refused")))
    response = client.post("/chat", json={"message": "hi"})
    assert response.status_code == 503


def test_health_and_ready():
    use(ScriptedLLM())
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["status"] == "ready"


def test_metrics_exposes_agent_counters():
    use(ScriptedLLM(reply("hello")))
    client.post("/chat", json={"message": "hi"})
    text = client.get("/metrics").text
    assert "agent_requests_total" in text
    assert "agent_llm_tokens_total" in text
