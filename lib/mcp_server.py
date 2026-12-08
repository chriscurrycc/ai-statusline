"""Minimal stdio MCP server for Codex CLI `status_line_provider`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .render import build_codex_ui_tree, build_statusline

CODEX_RESOURCE_URI = "ui://ai-statusline/statusline"


def run_mcp_server(
    entrypoint: Path,
    order: list[str] | None,
    use_color: bool,
    stale_seconds: int,
    enable_bg_refresh: bool,
) -> None:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        msg_id = msg.get("id")
        method = msg.get("method", "")

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": {"name": "ai-statusline", "version": "1.0.0"},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "tools": [
                        {
                            "name": "get_statusline",
                            "title": "ai-statusline",
                            "description": "Render multi-provider AI CLI status line (Codex primary, Agy secondary).",
                            "inputSchema": {
                                "type": "object",
                                "properties": {},
                                "additionalProperties": True,
                            },
                            "_meta": {
                                "openai/ui": {
                                    "entrypoints": [
                                        {
                                            "type": "statusline",
                                            "resourceUri": CODEX_RESOURCE_URI,
                                        }
                                    ]
                                }
                            },
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "resources/list":
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "resources": [
                        {
                            "uri": CODEX_RESOURCE_URI,
                            "name": "ai-statusline",
                            "mimeType": "application/json",
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "resources/read":
            params = msg.get("params") or {}
            uri = params.get("uri") or CODEX_RESOURCE_URI
            meta = params.get("_meta") or {}
            snapshot = meta.get("com.openai/codex-statusline-state") or {}
            tree = build_codex_ui_tree(
                payload=snapshot if isinstance(snapshot, dict) else {},
                entrypoint=entrypoint,
                order=order,
                stale_seconds=stale_seconds,
                enable_bg_refresh=enable_bg_refresh,
            )
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(tree, ensure_ascii=False),
                        }
                    ]
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "tools/call":
            params = msg.get("params") or {}
            arguments = params.get("arguments") or {}
            text = build_statusline(
                host="codex",
                payload=arguments if isinstance(arguments, dict) else {},
                entrypoint=entrypoint,
                order=order,
                use_color=use_color,
                stale_seconds=stale_seconds,
                enable_bg_refresh=enable_bg_refresh,
            )
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": text}]},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif msg_id is not None:
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
