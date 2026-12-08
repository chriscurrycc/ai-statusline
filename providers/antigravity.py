"""Antigravity CLI (`agy`) status line provider."""

from __future__ import annotations

import time
from typing import Any

from . import (
    ProviderSpec,
    format_cwd_basename,
    format_duration,
    get_git_info,
    remaining_pct_from_bucket,
    safe_float,
)


def detect(payload: dict[str, Any]) -> bool:
    return "quota" in payload


def _extract_buckets(quota_obj: dict[str, Any]) -> tuple[float | None, str, float | None, str]:
    primary_rem: float | None = None
    primary_reset = ""
    weekly_rem: float | None = None
    weekly_reset = ""

    direct = remaining_pct_from_bucket(quota_obj)
    if direct is not None:
        secs = safe_float(quota_obj.get("reset_in_seconds"))
        if secs is not None and secs > 86400:
            weekly_rem, weekly_reset = direct, format_duration(secs)
        else:
            primary_rem, primary_reset = direct, format_duration(secs)

    fallback_short: tuple[float, str] | None = None
    fallback_long: tuple[float, str] | None = None

    for key, bucket in quota_obj.items():
        if not isinstance(bucket, dict) or bucket.get("disabled") is True:
            continue
        rem = remaining_pct_from_bucket(bucket)
        if rem is None:
            continue
        secs = safe_float(bucket.get("reset_in_seconds"))
        reset_str = format_duration(secs)
        k = key.lower()

        if any(tok in k for tok in ("5h", "five_hour", "five-hour", "session", "primary", "hourly")):
            primary_rem, primary_reset = rem, reset_str
        elif any(tok in k for tok in ("7d", "week", "seven_day", "seven-day", "secondary")):
            weekly_rem, weekly_reset = rem, reset_str
        elif secs is not None:
            if secs <= 86400 and fallback_short is None:
                fallback_short = (rem, reset_str)
            elif secs > 86400 and fallback_long is None:
                fallback_long = (rem, reset_str)

    if primary_rem is None and fallback_short is not None:
        primary_rem, primary_reset = fallback_short
    if weekly_rem is None and fallback_long is not None:
        weekly_rem, weekly_reset = fallback_long

    return primary_rem, primary_reset, weekly_rem, weekly_reset


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    model_obj = payload.get("model") or {}
    if isinstance(model_obj, str):
        model_name = model_obj
    else:
        model_name = model_obj.get("display_name") or model_obj.get("name") or model_obj.get("id") or "Agy"

    ctx_obj = payload.get("context_window") or {}
    ctx_rem = remaining_pct_from_bucket(ctx_obj) if isinstance(ctx_obj, dict) else None

    quota_obj = payload.get("quota") or {}
    if isinstance(quota_obj, dict):
        primary_rem, primary_reset, weekly_rem, weekly_reset = _extract_buckets(quota_obj)
    else:
        primary_rem, primary_reset, weekly_rem, weekly_reset = None, "", None, ""

    ws = payload.get("workspace") or {}
    cwd = ws.get("current_dir") or payload.get("cwd") or ""
    project_name = format_cwd_basename(cwd)
    branch = ws.get("git_branch") or ""
    dirty = False
    if not branch and cwd:
        branch, dirty = get_git_info(cwd)

    return {
        "provider": "agy",
        "model": str(model_name),
        "project": project_name,
        "context_remaining_pct": ctx_rem,
        "primary_remaining_pct": primary_rem,
        "primary_reset": primary_reset,
        "weekly_remaining_pct": weekly_rem,
        "weekly_reset": weekly_reset,
        "git_branch": branch,
        "git_dirty": dirty,
        "updated_at": int(time.time()),
    }


PROVIDER = ProviderSpec(
    id="agy",
    label="Agy",
    normalize=normalize,
    detect=detect,
    codexbar_name="antigravity",
    priority=10,
)
