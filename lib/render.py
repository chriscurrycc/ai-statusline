"""ANSI and Codex MCP UiTree renderers (Catppuccin Mocha + robbyrussell prompt style)."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

from providers import default_order_for, detect_host, normalize_for, provider_label, safe_float

from .cache import (
    DEFAULT_STALE_SECONDS,
    dump_debug_payload,
    maybe_spawn_bg_refresh,
    update_state_entry,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# Standard ANSI colors (matching oh-my-zsh `robbyrussell` prompt)
RESET = "\x1b[0m"
BOLD = "\x1b[1m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
BLUE = "\x1b[34m"
CYAN = "\x1b[36m"

# Catppuccin Mocha TrueColor palette
SUBTEXT = "\x1b[38;2;166;173;200m"   # #A6ADC8 - muted reset timers
TEXT = "\x1b[38;2;205;214;244m"      # #CDD6F4 - model name
SECONDARY = "\x1b[38;2;147;153;178m" # #9399B2 - legible slate for secondary AI
MUTED = "\x1b[38;2;108;112;134m"     # #6C7086 - secondary metadata & empty track
DARK_GRAY = "\x1b[38;2;88;91;112m"   # #585B70 - primary track & separators
SKY = "\x1b[38;2;137;220;235m"       # #89DCEB - provider badge
TEAL = "\x1b[38;2;148;226;213m"      # #94E2D5 - context window
PEACH = "\x1b[38;2;250;179;135m"     # #FAB387 - primary quota (highest visual priority)
LAVENDER = "\x1b[38;2;180;190;254m"  # #B4BEFE - weekly quota

COLOR_CTX = TEAL
COLOR_5H = PEACH
COLOR_7D = LAVENDER

# Hex equivalents for Codex MCP UiTree
HEX_SUBTEXT = "#a6adc8"
HEX_TEXT = "#cdd6f4"
HEX_SECONDARY = "#9399b2"
HEX_MUTED = "#6c7086"
HEX_DARK_GRAY = "#585b70"
HEX_SKY = "#89dceb"
HEX_CTX = "#94e2d5"
HEX_5H = "#fab387"
HEX_7D = "#b4befe"


def colorize(text: str, color: str, use_color: bool = True) -> str:
    if not use_color or not color:
        return text
    return f"{color}{text}{RESET}"


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def get_terminal_width() -> int | None:
    """Detect live terminal width via COLUMNS env var or /dev/tty."""
    env_cols = os.environ.get("COLUMNS")
    if env_cols and env_cols.isdigit() and int(env_cols) > 0:
        return int(env_cols)
    try:
        fd = os.open("/dev/tty", os.O_RDONLY)
        try:
            return os.get_terminal_size(fd).columns
        finally:
            os.close(fd)
    except Exception:
        return None


def render_bar(
    remaining_pct: float,
    width: int = 10,
    fill_color: str = GREEN,
    fill_char: str = "█",
    empty_char: str = "░",
    use_color: bool = True,
) -> str:
    clamped = max(0.0, min(100.0, remaining_pct))
    filled = round((clamped / 100.0) * width)
    empty = width - filled
    if not use_color:
        return f"{fill_char * filled}{empty_char * empty}"
    return f"{fill_color}{fill_char * filled}{DARK_GRAY}{empty_char * empty}{RESET}"


def join_wrapping(parts: list[str], sep: str, max_width: int | None) -> str:
    if not parts:
        return ""
    if not max_width or max_width <= 0:
        return sep.join(parts)
    budget = max(20, max_width - 2)
    sep_w = visible_len(sep)
    lines: list[str] = []
    cur = parts[0]
    cur_w = visible_len(cur)
    for part in parts[1:]:
        pw = visible_len(part)
        if cur_w + sep_w + pw <= budget:
            cur = f"{cur}{sep}{part}"
            cur_w += sep_w + pw
        else:
            lines.append(cur)
            cur = part
            cur_w = pw
    lines.append(cur)
    return "\n".join(lines)


def format_age_tag(updated_at: int, now: int) -> str:
    age = max(0, now - updated_at)
    if age >= 86400:
        return f"[{age // 86400}d ago]"
    if age >= 3600:
        return f"[{age // 3600}h ago]"
    if age >= 600:
        return f"[{age // 60}m ago]"
    return ""


# ---------------------------------------------------------------------------
# ANSI renderer (Antigravity CLI / stdout mode)
# ---------------------------------------------------------------------------


def format_primary_metric(
    label: str,
    rem_pct: float | None,
    color: str,
    reset_str: str = "",
    use_color: bool = True,
) -> str:
    if rem_pct is None:
        return ""
    bar = render_bar(rem_pct, width=10, fill_color=color, fill_char="█", empty_char="░", use_color=use_color)
    pct_str = colorize(f"{rem_pct:.0f}%", color, use_color)
    suffix = colorize(f" ({reset_str})", SUBTEXT, use_color) if reset_str else ""
    if label:
        lbl = colorize(label, color, use_color)
        return f"{lbl} {bar} {pct_str}{suffix}"
    return f"{bar} {pct_str}{suffix}"


def render_primary_line(info: dict[str, Any], use_color: bool, max_width: int | None = None) -> str:
    parts: list[str] = []

    arrow = colorize("➜", f"{BOLD}{GREEN}", use_color)
    project = info.get("project") or ""
    branch = info.get("git_branch") or ""
    dirty = bool(info.get("git_dirty"))
    proj_str = colorize(project, CYAN, use_color) if project else ""
    git_str = ""
    if branch:
        dirty_suffix = f" {colorize('✗', YELLOW, use_color)}" if dirty else ""
        git_str = (
            f"{colorize('git:(', f'{BOLD}{BLUE}', use_color)}"
            f"{colorize(branch, RED, use_color)}"
            f"{colorize(')', BLUE, use_color)}"
            f"{dirty_suffix}"
        )
    loc_bits = [bit for bit in (proj_str, git_str) if bit]
    parts.append(f"{arrow} {' '.join(loc_bits)}" if loc_bits else arrow)

    provider = info.get("provider", "agy")
    label = provider_label(provider)
    badge = colorize(f"✦ {label}", f"{BOLD}{SKY}", use_color)
    model = info.get("model") or ""
    model_chunks = [badge]
    if model and model.lower() not in (label.lower(), "antigravity"):
        model_chunks.append(colorize(model, TEXT, use_color))
    ctx_seg = format_primary_metric("", safe_float(info.get("context_remaining_pct")), COLOR_CTX, "", use_color)
    if ctx_seg:
        model_chunks.append(ctx_seg)
    parts.append(" ".join(model_chunks))

    p_rem = safe_float(info.get("primary_remaining_pct"))
    w_rem = safe_float(info.get("weekly_remaining_pct"))
    q5_seg = format_primary_metric("5h", p_rem, COLOR_5H, info.get("primary_reset", ""), use_color)
    if q5_seg:
        parts.append(q5_seg)
    q7_color = COLOR_5H if p_rem is None else COLOR_7D
    q7_seg = format_primary_metric("7d", w_rem, q7_color, info.get("weekly_reset", ""), use_color)
    if q7_seg:
        parts.append(q7_seg)

    sep = colorize(" | ", DARK_GRAY, use_color)
    return join_wrapping(parts, sep, max_width)


def format_secondary_metric(label: str, rem_pct: float | None, reset_str: str, use_color: bool) -> str:
    if rem_pct is None:
        return ""
    bar = render_bar(rem_pct, width=6, fill_color=SECONDARY, fill_char="━", empty_char="─", use_color=use_color)
    lbl = colorize(label, SECONDARY, use_color)
    pct = colorize(f"{rem_pct:.0f}%", SECONDARY, use_color)
    suffix = colorize(f" ({reset_str})", MUTED, use_color) if reset_str else ""
    return f"{lbl} {bar} {pct}{suffix}"


def render_secondary_line(others: list[str], state: dict[str, Any], use_color: bool) -> str:
    now = int(time.time())
    chunks: list[str] = []
    for p in others:
        label = provider_label(p)
        entry = state.get(p)
        if not isinstance(entry, dict):
            chunks.append(colorize(f"{label} --", MUTED, use_color))
            continue

        q_parts: list[str] = []
        q5 = format_secondary_metric("5h", safe_float(entry.get("primary_remaining_pct")), entry.get("primary_reset", ""), use_color)
        if q5:
            q_parts.append(q5)
        q7 = format_secondary_metric("7d", safe_float(entry.get("weekly_remaining_pct")), entry.get("weekly_reset", ""), use_color)
        if q7:
            q_parts.append(q7)

        if not q_parts:
            chunks.append(colorize(f"{label} --", MUTED, use_color))
            continue

        age_str = format_age_tag(int(entry.get("updated_at", 0)), now)
        body = colorize(" · ", MUTED, use_color).join(q_parts)
        tail = f" {colorize(age_str, MUTED, use_color)}" if age_str else ""
        chunks.append(f"{colorize(label, SECONDARY, use_color)} {body}{tail}")

    if not chunks:
        return ""
    sep = colorize("  |  ", MUTED, use_color)
    return colorize("↳ ", MUTED, use_color) + sep.join(chunks)


def build_statusline(
    host: str,
    payload: dict[str, Any],
    entrypoint: Path,
    order: list[str] | None = None,
    use_color: bool = True,
    stale_seconds: int = DEFAULT_STALE_SECONDS,
    enable_bg_refresh: bool = False,
) -> str:
    resolved_host = detect_host(payload) if host == "auto" else host
    dump_debug_payload(resolved_host, payload)

    current_info = normalize_for(resolved_host, payload)
    state = update_state_entry(resolved_host, current_info)

    providers = order or default_order_for(resolved_host)
    others = [p for p in providers if p != resolved_host]
    if enable_bg_refresh:
        maybe_spawn_bg_refresh(entrypoint, others, state, stale_seconds)

    line1 = render_primary_line(current_info, use_color=use_color, max_width=get_terminal_width())
    line2 = render_secondary_line(others, state, use_color=use_color)
    return f"{line1}\n{line2}" if line2 else line1


# ---------------------------------------------------------------------------
# Codex MCP UiTree renderer (matches codex-rs/tui/src/ui_tree.rs)
# ---------------------------------------------------------------------------


def ui_text(content: str, color: str | None = None, bold: bool = False) -> dict[str, Any]:
    props: dict[str, Any] = {"preserveWhitespace": True}
    if color:
        props["color"] = color
    if bold:
        props["weight"] = "bold"
    return {"type": "text", "props": props, "children": [content]}


def ui_span(children: list[dict[str, Any]], max_lines: int | None = None) -> dict[str, Any]:
    props: dict[str, Any] = {"preserveWhitespace": True}
    if max_lines is not None:
        props["maxLines"] = max_lines
    return {"type": "text", "props": props, "children": children}


def ui_bar_nodes(
    rem_pct: float,
    width: int,
    fill_color: str,
    fill_char: str = "█",
    empty_char: str = "░",
) -> list[dict[str, Any]]:
    clamped = max(0.0, min(100.0, rem_pct))
    filled = round((clamped / 100.0) * width)
    empty = width - filled
    nodes: list[dict[str, Any]] = []
    if filled > 0:
        nodes.append(ui_text(fill_char * filled, color=fill_color))
    if empty > 0:
        nodes.append(ui_text(empty_char * empty, color=HEX_DARK_GRAY))
    return nodes


def ui_metric_nodes(label: str, rem_pct: float | None, color: str, reset_str: str = "") -> list[dict[str, Any]]:
    if rem_pct is None:
        return []
    nodes: list[dict[str, Any]] = []
    if label:
        nodes.append(ui_text(f"{label} ", color=color))
    nodes.extend(ui_bar_nodes(rem_pct, 10, color, "█", "░"))
    nodes.append(ui_text(f" {rem_pct:.0f}%", color=color))
    if reset_str:
        nodes.append(ui_text(f" ({reset_str})", color=HEX_SUBTEXT))
    return nodes


def build_codex_ui_tree(
    payload: dict[str, Any],
    entrypoint: Path,
    order: list[str] | None = None,
    stale_seconds: int = DEFAULT_STALE_SECONDS,
    enable_bg_refresh: bool = False,
) -> dict[str, Any]:
    dump_debug_payload("codex", payload)
    current_info = normalize_for("codex", payload)
    state = update_state_entry("codex", current_info)

    providers = order or default_order_for("codex")
    others = [p for p in providers if p != "codex"]
    if enable_bg_refresh:
        maybe_spawn_bg_refresh(entrypoint, others, state, stale_seconds)

    row1_groups: list[dict[str, Any]] = []

    loc_children: list[dict[str, Any]] = [ui_text("➜", color="green", bold=True)]
    project = current_info.get("project") or ""
    branch = current_info.get("git_branch") or ""
    dirty = bool(current_info.get("git_dirty"))
    if project:
        loc_children.append(ui_text(f" {project}", color="cyan"))
    if branch:
        loc_children.append(ui_text(" git:(", color="blue", bold=True))
        loc_children.append(ui_text(branch, color="red"))
        loc_children.append(ui_text(")", color="blue"))
        if dirty:
            loc_children.append(ui_text(" ✗", color="yellow"))
    row1_groups.append(ui_span(loc_children))

    model_children: list[dict[str, Any]] = [ui_text("✦ Codex", color=HEX_SKY, bold=True)]
    model = current_info.get("model") or ""
    if model and model.lower() != "codex":
        model_children.append(ui_text(f" {model}", color=HEX_TEXT))
    ctx_nodes = ui_metric_nodes("", safe_float(current_info.get("context_remaining_pct")), HEX_CTX)
    if ctx_nodes:
        model_children.append(ui_text(" "))
        model_children.extend(ctx_nodes)
    row1_groups.append(ui_span(model_children))

    p_rem = safe_float(current_info.get("primary_remaining_pct"))
    w_rem = safe_float(current_info.get("weekly_remaining_pct"))
    q5_nodes = ui_metric_nodes("5h", p_rem, HEX_5H, current_info.get("primary_reset", ""))
    if q5_nodes:
        row1_groups.append(ui_span(q5_nodes))
    q7_hex = HEX_5H if p_rem is None else HEX_7D
    q7_nodes = ui_metric_nodes("7d", w_rem, q7_hex, current_info.get("weekly_reset", ""))
    if q7_nodes:
        row1_groups.append(ui_span(q7_nodes))

    row1 = {"type": "row", "props": {"gap": 2, "wrap": "wrap"}, "children": row1_groups}

    now = int(time.time())
    row2_children: list[dict[str, Any]] = []
    if others:
        row2_children.append(ui_text("↳ ", color=HEX_MUTED))
        for idx, p in enumerate(others):
            if idx > 0:
                row2_children.append(ui_text("  |  ", color=HEX_MUTED))
            label = provider_label(p)
            entry = state.get(p)
            if not isinstance(entry, dict):
                row2_children.append(ui_text(f"{label} --", color=HEX_MUTED))
                continue
            q_items: list[tuple[str, float, str]] = []
            ep_rem = safe_float(entry.get("primary_remaining_pct"))
            if ep_rem is not None:
                q_items.append(("5h", ep_rem, entry.get("primary_reset", "")))
            ew_rem = safe_float(entry.get("weekly_remaining_pct"))
            if ew_rem is not None:
                q_items.append(("7d", ew_rem, entry.get("weekly_reset", "")))
            if not q_items:
                row2_children.append(ui_text(f"{label} --", color=HEX_MUTED))
                continue
            row2_children.append(ui_text(f"{label} ", color=HEX_SECONDARY))
            for q_idx, (qlbl, qval, qrst) in enumerate(q_items):
                if q_idx > 0:
                    row2_children.append(ui_text(" · ", color=HEX_MUTED))
                row2_children.append(ui_text(f"{qlbl} ", color=HEX_SECONDARY))
                row2_children.extend(ui_bar_nodes(qval, 6, HEX_SECONDARY, "━", "─"))
                row2_children.append(ui_text(f" {qval:.0f}%", color=HEX_SECONDARY))
                if qrst:
                    row2_children.append(ui_text(f" ({qrst})", color=HEX_MUTED))
            age_str = format_age_tag(int(entry.get("updated_at", 0)), now)
            if age_str:
                row2_children.append(ui_text(f" {age_str}", color=HEX_MUTED))

    if row2_children:
        return {"type": "col", "props": {"gap": 0}, "children": [row1, ui_span(row2_children)]}
    return row1
