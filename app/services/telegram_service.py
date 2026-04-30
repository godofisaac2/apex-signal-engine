from __future__ import annotations

from typing import Any

import requests

from app.core.config import settings


class TelegramPublishError(ValueError):
    pass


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
        f"Quality grade: {_value(signal.get('quality_grade'))}",
        f"Entry: {_value(signal.get('entry'))}",
        f"Stop Loss: {_value(signal.get('stop_loss'))}",
        f"Take Profit 1: {_value(signal.get('take_profit_1'))}",
        f"Take Profit 2: {_value(signal.get('take_profit_2'))}",
    ]

    if signal.get("risk_level") is not None:
        lines.append(f"Risk level: {_value(signal.get('risk_level'))}")

    if reasons:
        lines.extend(["", "Reasons / scoring summary:"])
        lines.extend(f"- {reason}" for reason in reasons[:6])

    if warnings:
        lines.extend(["", "Warnings:"])
        lines.extend(f"- {warning}" for warning in warnings[:5])

    lines.extend(["", "Decision-support signal only. Manage risk appropriately."])
    return "\n".join(lines)


def validate_publish_eligibility(signal: dict[str, Any]) -> None:
    if not signal.get("publish_eligible"):
        raise TelegramPublishError("Signal is not publish eligible.")
    if signal.get("status") != "ACTIVE":
        raise TelegramPublishError("Signal status must be ACTIVE before publishing.")
    if int(signal.get("confidence") or 0) < 75:
        raise TelegramPublishError("Signal confidence must be at least 75 before publishing.")
    if signal.get("signal_strength") not in {"STRONG_BUY", "STRONG_SELL"}:
        raise TelegramPublishError("Signal strength must be STRONG_BUY or STRONG_SELL before publishing.")

    missing_levels = [
        key
        for key in ("entry", "stop_loss", "take_profit_1", "take_profit_2")
        if signal.get(key) is None
    ]
    if missing_levels:
        raise TelegramPublishError(f"Signal is missing required trade levels: {', '.join(missing_levels)}.")

    if _risk_reward_number(signal.get("risk_reward")) < 1.5:
        raise TelegramPublishError("Signal risk_reward must be at least 1:1.5 before publishing.")


def send_signal_to_telegram(signal: dict[str, Any]) -> dict[str, Any]:
    validate_publish_eligibility(signal)
    message = format_signal_message(signal)

    if settings.telegram_dry_run:
        return {
            "success": True,
            "dry_run": True,
            "message": message,
            "telegram_response": None,
        }

    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return {
            "success": False,
            "dry_run": False,
            "message": message,
            "error": "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be configured when TELEGRAM_DRY_RUN is false.",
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
            "telegram_response": None,
        }
    except ValueError:
        telegram_response = {"raw": response.text}

    return {
        "success": response.ok,
        "dry_run": False,
        "message": message,
        "telegram_response": telegram_response,
        **({} if response.ok else {"error": f"Telegram API returned HTTP {response.status_code}."}),
    }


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
