from fastapi.testclient import TestClient

from app.main import app
from app.schemas.copilot import COPILOT_DISCLAIMER


client = TestClient(app)


def _ask(question: str, **payload):
    response = client.post("/api/v1/copilot/ask", json={"question": question, **payload})
    assert response.status_code == 200
    data = response.json()
    assert data["answer"]
    assert isinstance(data["supporting_data"], dict)
    assert isinstance(data["data_context"], dict)
    assert data["disclaimer"] == COPILOT_DISCLAIMER
    return data


def test_copilot_answers_best_signal_question() -> None:
    payload = _ask("What is the best signal right now?", timeframe="1h")

    assert payload["intent"] == "best_signal"
    assert "top_signal" in payload["supporting_data"]
    assert payload["suggested_actions"]


def test_copilot_explains_specific_signal_question() -> None:
    payload = _ask("Why is EURUSD sell?", pair="EURUSD", timeframe="1h")

    assert payload["intent"] == "explain_signal"
    assert payload["pair"] == "EURUSD"
    assert "signal" in payload["supporting_data"]
    assert "confidence" in payload["answer"].lower()


def test_copilot_lists_telegram_candidates() -> None:
    payload = _ask("What can I send to Telegram?", context_type="telegram")

    assert payload["intent"] == "telegram_candidates"
    assert "candidates" in payload["supporting_data"]
    assert isinstance(payload["supporting_data"]["candidates"], list)


def test_copilot_answers_technical_summary_question() -> None:
    payload = _ask("technical summary for GBPJPY", timeframe="1h")

    assert payload["intent"] == "technical_summary"
    assert payload["pair"] == "GBPJPY"
    assert "summary" in payload["supporting_data"]
    assert "multi_timeframe" in payload["supporting_data"]
    assert "technical_summary" in payload["data_context"]


def test_copilot_warns_when_stale_or_incomplete_data_is_used(monkeypatch) -> None:
    from app.services import copilot_service as svc

    def fake_matrix(pair: str):
        return {
            "partial": True,
            "matrix": [{"timeframe": "1d", "summary": "DATA_UNAVAILABLE", "data_available": False}],
        }

    monkeypatch.setattr(svc, "get_technical_matrix", fake_matrix)
    payload = _ask("technical summary for EURUSD", pair="EURUSD", timeframe="1h")

    assert "Data is stale/incomplete. Re-scan before acting." in payload["answer"]


def test_copilot_answers_performance_question() -> None:
    client.get("/api/v1/signals")
    payload = _ask("What is the performance and win rate?", context_type="performance")

    assert payload["intent"] == "performance_summary"
    assert "performance" in payload["supporting_data"]
    assert "win rate" in payload["answer"].lower()


def test_copilot_general_help_has_capabilities() -> None:
    payload = _ask("What can you do?")

    assert payload["intent"] == "general_help"
    assert "capabilities" in payload["supporting_data"]
