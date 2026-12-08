"""Auto-discovered provider registry and shared parsing helpers.

To add a new AI CLI provider (e.g., Claude Code), drop a single module into
`providers/<name>.py` exporting a `PROVIDER = ProviderSpec(...)` instance.
No changes to `statusline.py`, `lib/cache.py`, or `lib/render.py` are required.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    normalize: Callable[[dict[str, Any]], dict[str, Any]]
    detect: Callable[[dict[str, Any]], bool]
    codexbar_name: str | None = None
    priority: int = 100


# ---------------------------------------------------------------------------
# Shared parsing helpers for provider modules
# ---------------------------------------------------------------------------


def safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def format_duration(seconds: int | float | None) -> str:
    if seconds is None:
        return ""
    try:
        secs = int(seconds)
    except (TypeError, ValueError):
        return ""
    if secs <= 0:
        return ""
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours > 0:
        return f"{hours}h {mins}m" if mins else f"{hours}h"
    return f"{max(1, mins)}m"


def remaining_pct_from_bucket(bucket: dict[str, Any]) -> float | None:
    """Convert remaining_fraction / remaining_percentage / used_percentage into remaining % (0..100)."""
    if not isinstance(bucket, dict):
        return None
    if "remaining_fraction" in bucket:
        val = safe_float(bucket.get("remaining_fraction"))
        if val is not None:
            pct = val * 100.0 if 0.0 <= val <= 1.0 else val
            return round(max(0.0, min(100.0, pct)), 1)
    for key in ("remaining_percentage", "remainingPercent", "remaining_percent"):
        val = safe_float(bucket.get(key))
        if val is not None:
            return round(max(0.0, min(100.0, val)), 1)
    for key in ("used_percentage", "usedPercent", "used_percent"):
        val = safe_float(bucket.get(key))
        if val is not None:
            return round(max(0.0, min(100.0, 100.0 - val)), 1)
    if "used_fraction" in bucket:
        val = safe_float(bucket.get("used_fraction"))
        if val is not None:
            used_pct = val * 100.0 if 0.0 <= val <= 1.0 else val
            return round(max(0.0, min(100.0, 100.0 - used_pct)), 1)
    return None


def format_cwd_basename(cwd: str) -> str:
    """Match zsh `%c` behavior: `~` for $HOME, `/` for root, otherwise directory basename."""
    if not cwd:
        return ""
    try:
        p = Path(cwd).expanduser().resolve()
        if p == Path.home().resolve():
            return "~"
        return p.name or "/"
    except Exception:
        return Path(cwd).name or cwd


def get_git_info(cwd: str | None = None) -> tuple[str, bool]:
    target = cwd or os.getcwd()
    try:
        br = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=target,
            capture_output=True,
            text=True,
            timeout=0.4,
            check=False,
        )
        if br.returncode != 0:
            return "", False
        branch = br.stdout.strip()
        if not branch:
            return "", False
        st = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=target,
            capture_output=True,
            text=True,
            timeout=0.4,
            check=False,
        )
        dirty = bool(st.returncode == 0 and st.stdout.strip())
        return branch, dirty
    except Exception:
        return "", False


# ---------------------------------------------------------------------------
# Auto-discovery registry
# ---------------------------------------------------------------------------


def _discover_providers() -> dict[str, ProviderSpec]:
    specs: list[ProviderSpec] = []
    pkg_dir = Path(__file__).resolve().parent
    for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
        if mod_info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{mod_info.name}")
        spec = getattr(mod, "PROVIDER", None)
        if isinstance(spec, ProviderSpec):
            specs.append(spec)
    specs.sort(key=lambda s: (s.priority, s.id))
    return {s.id: s for s in specs}


REGISTRY: dict[str, ProviderSpec] = _discover_providers()


def provider_ids() -> list[str]:
    return list(REGISTRY.keys())


def provider_label(provider_id: str) -> str:
    spec = REGISTRY.get(provider_id)
    return spec.label if spec else provider_id


def default_order_for(host: str) -> list[str]:
    others = [pid for pid in REGISTRY if pid != host]
    return [host, *others] if host in REGISTRY else list(REGISTRY.keys())


def detect_host(payload: dict[str, Any]) -> str:
    if isinstance(payload, dict):
        for spec in REGISTRY.values():
            if spec.detect(payload):
                return spec.id
    return next(iter(REGISTRY), "agy")


def normalize_for(host: str, payload: dict[str, Any]) -> dict[str, Any]:
    spec = REGISTRY.get(host) or next(iter(REGISTRY.values()))
    return spec.normalize(payload)
