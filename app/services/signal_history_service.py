from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.schemas.history import HISTORY_PERFORMANCE_DISCLAIMER


OUTCOME_WIN_STATUSES = {"TP1_HIT", "TP2_HIT"}
OUTCOME_LOSS_STATUSES = {"STOP_LOSS_HIT", "SL_HIT"}
OUTCOME_OPEN_STATUS = "OPEN"

_SIGNAL_HISTORY_STORE: dict[str, dict[str, Any]] = {}


class SignalHistoryNotFoundError(ValueError):
    pass


def record_signal_history(signal: dict[str, Any]) -> Optional[dict[str, Any]]:
    signal_id = signal.get("signal_id")
    if not signal_id:
        return None

    now = _utc_now()
    existing = _SIGNAL_HISTORY_STORE.get(signal_id, {})
    record = {
        "signal_id": signal_id,
        "pair": str(signal.get("pair") or existing.get("pair") or "").upper(),
        "timeframe": signal.get("timeframe") or existing.get("timeframe") or "",
        "direction": signal.get("direction") or existing.get("direction") or "NEUTRAL",
        "signal_strength": signal.get("signal_strength") or existing.get("signal_strength") or "NEUTRAL",
        "confidence": int(signal.get("confidence") or existing.get("confidence") or 0),
        "quality_grade": signal.get("quality_grade") or existing.get("quality_grade") or "D",
        "confidence_band": signal.get("confidence_band") or existing.get("confidence_band") or _confidence_band(signal.get("confidence") or existing.get("confidence") or 0),
        "qa_status": signal.get("qa_status") or existing.get("qa_status") or "REVIEW",
        "status": signal.get("status") or existing.get("status") or "NO_TRADE",
        "publish_eligible": bool(signal.get("publish_eligible", existing.get("publish_eligible", False))),
        "outcome_status": signal.get("outcome_status") or existing.get("outcome_status") or _default_outcome(signal),
        "entry": _number_or_none(signal.get("entry", existing.get("entry"))),
        "stop_loss": _number_or_none(signal.get("stop_loss", existing.get("stop_loss"))),
        "take_profit_1": _number_or_none(signal.get("take_profit_1", existing.get("take_profit_1"))),
        "take_profit_2": _number_or_none(signal.get("take_profit_2", existing.get("take_profit_2"))),
        "created_at": existing.get("created_at") or signal.get("created_at") or signal.get("calculated_timestamp") or now,
        "updated_at": now,
        "sent_to_telegram": bool(existing.get("sent_to_telegram", False)),
        "telegram_sent_at": existing.get("telegram_sent_at"),
        "telegram_status": existing.get("telegram_status"),
        "warnings": _warnings(signal.get("warnings", existing.get("warnings", []))),
    }
    _SIGNAL_HISTORY_STORE[signal_id] = record
    return record


def record_signals_history(signals: list[dict[str, Any]]) -> None:
    for signal in signals:
        record_signal_history(signal)


def mark_signal_sent_to_telegram(signal: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    record = record_signal_history(signal)
    if record is None:
        raise ValueError("Signal payload must include signal_id before Telegram history can be updated.")

    now = _utc_now()
    record.update(
        {
            "sent_to_telegram": True,
            "telegram_sent_at": now,
            "telegram_status": "DRY_RUN" if dry_run else "SENT",
            "updated_at": now,
        }
    )
    _SIGNAL_HISTORY_STORE[record["signal_id"]] = record
    return record


def list_signal_history(
    pair: Optional[str] = None,
    timeframe: Optional[str] = None,
    direction: Optional[str] = None,
    status: Optional[str] = None,
    outcome_status: Optional[str] = None,
    sent_to_telegram: Optional[bool] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    normalized_pair = _normalize_pair(pair)
    normalized_direction = direction.upper() if direction else None
    normalized_status = status.upper() if status else None
    normalized_outcome = outcome_status.upper() if outcome_status else None

    records = sorted(_SIGNAL_HISTORY_STORE.values(), key=lambda item: item["updated_at"], reverse=True)
    filtered = [
        record
        for record in records
        if (normalized_pair is None or record["pair"] == normalized_pair)
        and (timeframe is None or record["timeframe"] == timeframe)
        and (normalized_direction is None or record["direction"] == normalized_direction)
        and (normalized_status is None or record["status"] == normalized_status)
        and (normalized_outcome is None or record["outcome_status"] == normalized_outcome)
        and (sent_to_telegram is None or record["sent_to_telegram"] is sent_to_telegram)
    ]
    return filtered[: max(limit, 0)]


def get_signal_history(signal_id: str) -> dict[str, Any]:
    try:
        return _SIGNAL_HISTORY_STORE[signal_id]
    except KeyError as exc:
        raise SignalHistoryNotFoundError(f"Signal history record '{signal_id}' was not found.") from exc


def get_history_performance() -> dict[str, Any]:
    records = list(_SIGNAL_HISTORY_STORE.values())
    return {
        **_summarize(records),
        "by_pair": _bucket(records, "pair"),
        "by_timeframe": _bucket(records, "timeframe"),
        "by_direction": _bucket(records, "direction"),
        "by_confidence_band": _bucket(records, "confidence_band"),
        "by_qa_status": _bucket(records, "qa_status"),
        "by_publish_eligible": _bucket(records, "publish_eligible"),
        "by_signal_strength": _bucket(records, "signal_strength"),
        "by_quality_grade": _bucket(records, "quality_grade"),
        "recent_outcomes": sorted(records, key=lambda item: item["updated_at"], reverse=True)[:10],
        "grade_distribution": _counts(records, "quality_grade"),
        "disclaimer": HISTORY_PERFORMANCE_DISCLAIMER,
    }


def clear_signal_history() -> None:
    _SIGNAL_HISTORY_STORE.clear()


def _bucket(records: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    values = sorted({str(record.get(key) or "UNKNOWN") for record in records})
    return {
        value: _summarize([record for record in records if str(record.get(key) or "UNKNOWN") == value])
        for value in values
    }


def _counts(records: list[dict[str, Any]], key: str) -> dict[str, int]:
    values = sorted({str(record.get(key) or "UNKNOWN") for record in records})
    return {value: sum(1 for record in records if str(record.get(key) or "UNKNOWN") == value) for value in values}


def _summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    active = sum(1 for record in records if record["status"] == "ACTIVE")
    watchlist = sum(1 for record in records if record["status"] == "WATCHLIST")
    no_trade = sum(1 for record in records if record["status"] == "NO_TRADE")
    telegram_sent = sum(1 for record in records if record["sent_to_telegram"])
    wins = sum(1 for record in records if record["outcome_status"] in OUTCOME_WIN_STATUSES)
    losses = sum(1 for record in records if record["outcome_status"] in OUTCOME_LOSS_STATUSES)
    open_signals = sum(1 for record in records if record["outcome_status"] == OUTCOME_OPEN_STATUS)
    confidences = [record["confidence"] for record in records]
    return {
        "total_signals": total,
        "active_signals": active,
        "watchlist_signals": watchlist,
        "no_trade_signals": no_trade,
        "telegram_sent_count": telegram_sent,
        "wins": wins,
        "losses": losses,
        "open_signals": open_signals,
        "win_rate": round((wins / (wins + losses)) * 100, 2) if wins + losses else 0.0,
        "average_confidence": round(sum(confidences) / len(confidences), 2) if confidences else 0.0,
    }


def _default_outcome(signal: dict[str, Any]) -> str:
    return "NO_TRADE" if signal.get("status") == "NO_TRADE" else "OPEN"


def _confidence_band(confidence: int) -> str:
    confidence = int(confidence or 0)
    if confidence >= 90:
        return "INSTITUTIONAL_GRADE"
    if confidence >= 80:
        return "HIGH_CONVICTION"
    if confidence >= 65:
        return "MODERATE"
    if confidence >= 50:
        return "LOW"
    return "AVOID"


def _warnings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _normalize_pair(pair: Optional[str]) -> Optional[str]:
    if pair is None:
        return None
    return pair.replace("/", "").replace("_", "").upper()


def _number_or_none(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
