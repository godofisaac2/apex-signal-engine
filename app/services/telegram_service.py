from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from app.core.config import settings


class TelegramPublishError(ValueError):
    def __init__(self, message: str, blockers: list[str] | None = None) -> None:
        super().__init__(message)
        self.blockers = blockers or []


TELEGRAM_API_BASE = "https://api.telegram.org"


def format_signal_message(signal: dict[str, Any]) -> str:
    reasons = _as_list(signal.get("reasons")) or _scoring_summary(signal.get("scoring_breakdown", {}))
    warnings = _as_list(signal.get("warnings"))

    lines = [
        "🚨 Apex AI Signal",
        "",
        f"Pair: {_value(signal.get('pair'))}",
        f"Timeframe: {_value(signal.get('timeframe'))}",
        f"Direction: {_value(signal.get('direction'))}",
        f"Signal strength: {_value(signal.get('signal_strength'))}",
        f"Confidence: {_format_confidence(signal.get('confidence'))}",
        f"Confidence band: {_value(signal.get('confidence_band'))}",
        f"QA status: {_value(signal.get('qa_status'))}",
        f"Quality grade: {_value(signal.get('quality_grade'))}",
        f"Entry: {_value(signal.get('entry'))}",
        f"Stop Loss: {_value(signal.get('stop_loss'))}",
        f"Take Profit 1: {_value(signal.get('take_profit_1'))}",
        f"Take Profit 2: {_value(signal.get('take_profit_2'))}",
        f"Risk reward: {_value(signal.get('risk_reward'))}",
        f"Spread status: {_value(signal.get('spread_status'))}",
    ]

    if signal.get("risk_level") is not None:
        lines.append(f"Risk level: {_value(signal.get('risk_level'))}")

    if reasons:
        lines.extend(["", "Key reason summary:"])
        lines.extend(f"- {reason}" for reason in reasons[:6])

    if signal.get("invalidation"):
        lines.extend(["", f"Invalidation: {_value(signal.get('invalidation'))}"])

    if warnings:
        lines.extend(["", "Warnings:"])
        lines.extend(f"- {warning}" for warning in warnings[:5])

    lines.extend([
        "",
        "Decision-support signal only. Manage risk appropriately.",
        f"Timestamp: {datetime.now(timezone.utc).isoformat()}",
    ])
    return "\n".join(lines)


def publish_blockers(signal: dict[str, Any]) -> list[str]:
    blockers = list(_as_list(signal.get("publish_blockers")))
    if not signal.get("publish_eligible"):
        blockers.append("Signal is not publish eligible.")
    if signal.get("status") != "ACTIVE":
        blockers.append("Signal status must be ACTIVE before publishing.")
    if signal.get("qa_status") != "PASS":
        blockers.append("Signal QA status must be PASS before publishing.")
    if signal.get("confidence_band") not in {"HIGH_CONVICTION", "INSTITUTIONAL_GRADE"}:
        blockers.append("Signal confidence band must be HIGH_CONVICTION or INSTITUTIONAL_GRADE before publishing.")
    if not signal.get("data_available", True):
        blockers.append("Signal data must be available before publishing.")
    if signal.get("severe_conflict") is True:
        blockers.append("Signal has a severe conflict and cannot be published.")
    if signal.get("spread_status") == "TOO_WIDE":
        blockers.append("Signal spread is TOO_WIDE and cannot be published.")
    if signal.get("price_reconciliation_status") == "FAIL":
        blockers.append("Signal price reconciliation failed and cannot be published.")
    if int(signal.get("confidence") or 0) < 80:
        blockers.append("Signal confidence must be at least 80 before publishing.")
    if signal.get("signal_strength") not in {"STRONG_BUY", "STRONG_SELL"}:
        blockers.append("Signal strength must be STRONG_BUY or STRONG_SELL before publishing.")

    missing_levels = [
        key
        for key in ("entry", "stop_loss", "take_profit_1", "take_profit_2")
        if signal.get(key) is None
    ]
    if missing_levels:
        blockers.append(f"Signal is missing required trade levels: {', '.join(missing_levels)}.")

    if _risk_reward_number(signal.get("risk_reward")) < 1.5:
        blockers.append("Signal risk_reward must be at least 1:1.5 before publishing.")
    return _unique(blockers)


def validate_publish_eligibility(signal: dict[str, Any]) -> None:
    blockers = publish_blockers(signal)
    if blockers:
        raise TelegramPublishError("Signal blocked by Telegram publishing guardrails.", blockers)


def send_signal_to_telegram(signal: dict[str, Any]) -> dict[str, Any]:
    message = format_signal_message(signal)
    blockers = publish_blockers(signal)
    if blockers:
        return {
            "success": False,
            "dry_run": settings.telegram_dry_run,
            "message": message,
            "error": "Signal blocked by Telegram publishing guardrails.",
            "publish_blockers": blockers,
            "telegram_response": None,
        }

    if settings.telegram_dry_run:
        return {
            "success": True,
            "dry_run": True,
            "message": message,
            "publish_blockers": [],
            "telegram_response": None,
        }

    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return {
            "success": False,
            "dry_run": False,
            "message": message,
            "error": "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be configured when TELEGRAM_DRY_RUN is false.",
            "publish_blockers": [],
            "telegram_response": None,
        }

    url = f"{TELEGRAM_API_BASE}/bot{settings.telegram_bot_token}/sendMessage"
    try:
        response = requests.post(
            url,
            json={
                "chat_id": settings.telegram_chat_id,
                "text": message,
                "disable_web_page_preview": True,
            },
            timeout=10,
        )
        telegram_response = response.json() if response.content else {}
    except requests.RequestException as exc:
        return {
            "success": False,
            "dry_run": False,
            "message": message,
            "error": f"Telegram request failed: {exc}",
            "publish_blockers": [],
            "telegram_response": None,
        }
    except ValueError:
        telegram_response = {"raw": response.text}

    return {
        "success": response.ok,
        "dry_run": False,
        "message": message,
        "telegram_response": telegram_response,
        "publish_blockers": [],
        **({} if response.ok else {"error": f"Telegram API returned HTTP {response.status_code}."}),
    }


def _unique(items: list[str]) -> list[str]:
    unique_items = []
    seen = set()
    for item in items:
        if item and item not in seen:
            unique_items.append(item)
            seen.add(item)
    return unique_items


def _value(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return str(value)


def _format_confidence(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{int(value)}%"
    except (TypeError, ValueError):
        return str(value)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    if isinstance(value, dict):
        items: list[str] = []
        for group_value in value.values():
            items.extend(_as_list(group_value))
        return items
    return [str(value)]


def _scoring_summary(scoring_breakdown: dict[str, Any]) -> list[str]:
    if not scoring_breakdown:
        return []
    return [
        f"{key.replace('_', ' ')}: {value}"
        for key, value in scoring_breakdown.items()
    ]


def _risk_reward_number(risk_reward: str | float | int | None) -> float:
    if risk_reward is None:
        return 0.0
    if isinstance(risk_reward, (float, int)):
        return float(risk_reward)
    if isinstance(risk_reward, str) and ":" in risk_reward:
        try:
            return float(risk_reward.split(":", 1)[1])
        except ValueError:
            return 0.0
    try:
        return float(risk_reward)
    except (TypeError, ValueError):
        return 0.0
