#!/usr/bin/env python3
"""Unified, context-aware CLI status line for Antigravity and Codex."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lib.cache import DEFAULT_STALE_SECONDS, refresh_from_codexbar
from lib.mcp_server import run_mcp_server
from lib.render import build_statusline
from providers import provider_ids

ENTRYPOINT = Path(__file__).resolve()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unified context-aware status line for Antigravity and Codex."
    )
    parser.add_argument(
        "--host",
        choices=["auto", *provider_ids()],
        default="auto",
        help="Calling CLI host (default: auto-detect from stdin JSON).",
    )
    parser.add_argument(
        "--order",
        default="",
        help="Comma-separated display order, e.g. 'agy,codex' or 'codex,agy'.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI color codes.",
    )
    parser.add_argument(
        "--stale-seconds",
        type=int,
        default=DEFAULT_STALE_SECONDS,
        help="Seconds before optional codexbar background refresh is triggered (default: 300).",
    )
    parser.add_argument(
        "--refresh-via-codexbar",
        action="store_true",
        help="Opt-in: spawn background `codexbar` refresh when cached data is stale.",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run as a stdio MCP server for Codex CLI `status_line_provider`.",
    )
    parser.add_argument(
        "--refresh-bg",
        default="",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    order = [p.strip() for p in args.order.split(",") if p.strip()] or None
    use_color = not args.no_color

    if args.refresh_bg:
        providers = [p.strip() for p in args.refresh_bg.split(",") if p.strip()]
        refresh_from_codexbar(providers)
        return 0

    if args.mcp:
        run_mcp_server(
            entrypoint=ENTRYPOINT,
            order=order,
            use_color=use_color,
            stale_seconds=args.stale_seconds,
            enable_bg_refresh=args.refresh_via_codexbar,
        )
        return 0

    raw = ""
    if not sys.stdin.isatty():
        raw = sys.stdin.read().strip()

    try:
        payload = json.loads(raw) if raw else {}
        if not isinstance(payload, dict):
            payload = {}
    except json.JSONDecodeError:
        payload = {}

    output = build_statusline(
        host=args.host,
        payload=payload,
        entrypoint=ENTRYPOINT,
        order=order,
        use_color=use_color,
        stale_seconds=args.stale_seconds,
        enable_bg_refresh=args.refresh_via_codexbar,
    )
    sys.stdout.write(output + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
