"""OpenAI Codex CLI (`codex`) status line provider."""

from __future__ import annotations

import json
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
    if any(k in payload for k in ("thread", "thread_id", "five_hour_limit", "weekly_limit")):
        return True
    model = payload.get("model")
    if model:
        model_str = json.dumps(model).lower()
        return any(tok in model_str for tok in ("codex", "gpt", "o3", "o4"))
    return False


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    now = int(time.time())
    thread = payload.get("thread") if isinstance(payload.get("thread"), dict) else {}
    account = payload.get("account") if isinstance(payload.get("account"), dict) else {}

    model_obj = thread.get("model") or payload.get("model") or payload.get("model_name") or "Codex"
    if isinstance(model_obj, dict):
        model_name = model_obj.get("display_name") or model_obj.get("name") or model_obj.get("id") or "Codex"
        reasoning = model_obj.get("reasoning_level") or model_obj.get("reasoning_effort")
        if reasoning:
            model_name = f"{model_name} ({str(reasoning).capitalize()})"
    else:
        model_name = str(model_obj)

    ctx_rem = safe_float(payload.get("context_remaining_percentage"))
    if ctx_rem is None:
        ctx_used = safe_float(payload.get("context_used_percentage"))
        if ctx_used is not None:
            ctx_rem = round(max(0.0, min(100.0, 100.0 - ctx_used)), 1)
    if ctx_rem is None:
        usage_obj = thread.get("usage") if isinstance(thread.get("usage"), dict) else {}
        ctx_obj = usage_obj.get("context") or payload.get("context_window") or {}
        if isinstance(ctx_obj, dict):
            ctx_rem = remaining_pct_from_bucket(ctx_obj)
            if ctx_rem is None:
                used_tok = safe_float(ctx_obj.get("used_tokens") or ctx_obj.get("tokens_used"))
                win_tok = safe_float(
                    ctx_obj.get("window_tokens") or ctx_obj.get("context_window") or ctx_obj.get("max_tokens")
                )
                if used_tok is not None and win_tok and win_tok > 0:
                    ctx_rem = round(max(0.0, min(100.0, (1.0 - used_tok / win_tok) * 100.0)), 1)

    primary_rem = None
    primary_reset = ""
    weekly_rem = None
    weekly_reset = ""

    rate_limits_list = account.get("rate_limits")
    if isinstance(rate_limits_list, list):
        chosen = None
        for item in rate_limits_list:
            if isinstance(item, dict) and str(item.get("limit_id", "")).lower() == "codex":
                chosen = item
                break
        if chosen is None and rate_limits_list and isinstance(rate_limits_list[0], dict):
            chosen = rate_limits_list[0]
        if isinstance(chosen, dict):
            for key in ("primary_limit", "secondary_limit"):
                lim = chosen.get(key)
                if not isinstance(lim, dict):
                    continue
                rem = remaining_pct_from_bucket(lim)
                if rem is None:
                    continue
                resets_at = safe_float(lim.get("resets_at"))
                reset_secs = max(0, int(resets_at) - now) if resets_at is not None else safe_float(lim.get("reset_in_seconds"))
                reset_str = format_duration(reset_secs)
                win_mins = safe_float(lim.get("window_minutes"))
                if win_mins is not None and win_mins > 1440:
                    weekly_rem, weekly_reset = rem, reset_str
                else:
                    primary_rem, primary_reset = rem, reset_str

    if primary_rem is None:
        five_h = payload.get("five_hour_limit") or (payload.get("rate_limits") or {}).get("primary") or {}
        if isinstance(five_h, dict):
            primary_rem = remaining_pct_from_bucket(five_h)
            primary_reset = str(five_h.get("reset_description") or format_duration(five_h.get("reset_in_seconds")) or "")
    if weekly_rem is None:
        wk = payload.get("weekly_limit") or (payload.get("rate_limits") or {}).get("secondary") or {}
        if isinstance(wk, dict):
            weekly_rem = remaining_pct_from_bucket(wk)
            weekly_reset = str(wk.get("reset_description") or format_duration(wk.get("reset_in_seconds")) or "")

    ws = thread.get("workspace") if isinstance(thread.get("workspace"), dict) else {}
    cwd = ws.get("cwd") or payload.get("cwd") or (payload.get("workspace") or {}).get("current_dir") or ""
    project_name = format_cwd_basename(cwd)
    branch = payload.get("git_branch") or ""
    dirty = False
    if not branch and cwd:
        branch, dirty = get_git_info(cwd)

    return {
        "provider": "codex",
        "model": model_name,
        "project": project_name,
        "context_remaining_pct": ctx_rem,
        "primary_remaining_pct": primary_rem,
        "primary_reset": primary_reset,
        "weekly_remaining_pct": weekly_rem,
        "weekly_reset": weekly_reset,
        "git_branch": branch,
        "git_dirty": dirty,
        "updated_at": now,
    }


PROVIDER = ProviderSpec(
    id="codex",
    label="Codex",
    normalize=normalize,
    detect=detect,
    codexbar_name="codex",
    priority=20,
)
