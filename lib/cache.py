"""Shared local cache (atomic + file-locked), debug dumps, and optional codexbar refresh."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from providers import REGISTRY, provider_label, remaining_pct_from_bucket

CACHE_DIR = Path(os.environ.get("AI_STATUSLINE_CACHE_DIR", Path.home() / ".cache" / "ai-statusline"))
STATE_FILE = CACHE_DIR / "state.json"
STATE_LOCK_FILE = CACHE_DIR / ".state.lock"
DEFAULT_STALE_SECONDS = 300


def load_state() -> dict[str, Any]:
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_state(state: dict[str, Any]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix="state_", suffix=".tmp", dir=str(CACHE_DIR))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, STATE_FILE)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
    except Exception:
        pass


def update_state_entry(host: str, info: dict[str, Any]) -> dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with open(STATE_LOCK_FILE, "w", encoding="utf-8") as lock_f:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
            try:
                state = load_state()
                prev = state.get(host) if isinstance(state.get(host), dict) else {}
                for k in ("primary_remaining_pct", "primary_reset", "weekly_remaining_pct", "weekly_reset"):
                    if info.get(k) in (None, "") and prev.get(k) not in (None, ""):
                        info[k] = prev[k]
                state[host] = info
                save_state(state)
                return state
            finally:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
    except Exception:
        state = load_state()
        state[host] = info
        save_state(state)
        return state


def dump_debug_payload(host: str, raw: Any) -> None:
    if os.environ.get("AI_STATUSLINE_DEBUG") not in ("1", "true", "TRUE", "yes"):
        return
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"last_{host}.json").write_text(
            json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def refresh_from_codexbar(providers: list[str]) -> None:
    codexbar_bin = shutil.which("codexbar")
    if not codexbar_bin:
        return
    for p in providers:
        spec = REGISTRY.get(p)
        cb_name = spec.codexbar_name if spec else None
        if not cb_name:
            continue
        try:
            proc = subprocess.run(
                [codexbar_bin, "--provider", cb_name, "--format", "json"],
                capture_output=True,
                text=True,
                timeout=4.0,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                continue
            data = json.loads(proc.stdout)
            entry = data[0] if isinstance(data, list) and data else data
            usage = (entry or {}).get("usage") or {}
            primary = usage.get("primary") or {}
            secondary = usage.get("secondary") or {}

            update: dict[str, Any] = {
                "provider": p,
                "model": provider_label(p),
                "updated_at": int(time.time()),
            }
            p_rem = remaining_pct_from_bucket(primary)
            s_rem = remaining_pct_from_bucket(secondary)
            if p_rem is not None:
                update["primary_remaining_pct"] = p_rem
                update["primary_reset"] = str(primary.get("resetDescription") or "")
            if s_rem is not None:
                update["weekly_remaining_pct"] = s_rem
                update["weekly_reset"] = str(secondary.get("resetDescription") or "")
            update_state_entry(p, update)
        except Exception:
            continue


def maybe_spawn_bg_refresh(
    entrypoint: Path,
    others: list[str],
    state: dict[str, Any],
    stale_seconds: int,
) -> None:
    if not shutil.which("codexbar"):
        return
    now = int(time.time())
    stale = [
        p for p in others
        if now - int((state.get(p) or {}).get("updated_at", 0)) > stale_seconds
    ]
    if not stale:
        return
    lock_file = CACHE_DIR / ".refresh.lock"
    try:
        if lock_file.exists() and (now - int(lock_file.stat().st_mtime)) < 30:
            return
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        lock_file.touch()
        subprocess.Popen(
            [sys.executable, str(entrypoint.resolve()), "--refresh-bg", ",".join(stale)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass
