# ai-statusline

A unified, context-aware CLI status line for **Antigravity CLI (`agy`)** and **Codex CLI (`codex`)**, maintained in a single zero-dependency Python 3 repository.

## Preview

All progress bars display **remaining %** with fixed category colors (Catppuccin Mocha TrueColor: Teal for context, Peach for primary quota, Lavender for weekly quota). The left prompt mirrors the `oh-my-zsh` `robbyrussell` theme, and the secondary CLI is rendered in muted slate with compact 6-cell bars.

When running in **Antigravity CLI** (`agy` primary, `codex` secondary):
```text
➜ my-app git:(main) | ✦ Agy Gemini 4 Neon (Medium) █████████░ 91% | 5h ████████░░ 82% (3h 12m) | 7d █████████░ 91% (5d 15h)
↳ Codex 7d ━───── 16% (1d 17h)
```

When running in **Codex CLI** (`codex` primary, `agy` secondary):
```text
➜ my-app git:(main)  ✦ Codex GPT-6.2-Astra (Medium) █████████░ 96%  7d ██░░░░░░░░ 16% (1d 17h)
↳ Agy 5h ━━━━── 66% (2h 31m) · 7d ━━━━━─ 88% (5d 15h)
```

## Features

- **Zero dependencies**: Pure Python 3 standard library; fast startup with no package install step.
- **Context-aware ordering**: Displays the active CLI on line 1 and the other CLI's cached quota on line 2 (`--host` / `--order`).
- **Shared local cache**: Atomically updates `~/.cache/ai-statusline/state.json` (with advisory file locking) on every refresh so both CLIs stay in sync without network calls or UI blocking.
- **Responsive wrapping**: Automatically wraps cleanly between groups on narrow terminals (native `UiTree` flex-wrap in Codex; live terminal width detection in Antigravity).
- **Codex MCP `UiTree` support**: Built-in stdio MCP server (`--mcp`) implementing Codex CLI v0.171.0+ `status_line_provider` (`openai/ui` entrypoint + `resources/read`).
- **Easy schema maintenance**: Isolated provider adapters (`normalize_antigravity`, `normalize_codex`) plus `AI_STATUSLINE_DEBUG=1` to dump raw incoming payloads to `~/.cache/ai-statusline/last_<host>.json`.

## Setup

```bash
chmod +x ~/dev/ai-statusline/statusline.py
```

### 1. Antigravity CLI (`~/.gemini/antigravity-cli/settings.json`)

Run once inside an `agy` session:
```text
/statusline ~/dev/ai-statusline/statusline.py --host agy --order agy,codex
```

Or add directly to `~/.gemini/antigravity-cli/settings.json` (see `examples/antigravity-settings.json`):
```json
{
  "statusLine": {
    "type": "command",
    "command": "~/dev/ai-statusline/statusline.py --host agy --order agy,codex",
    "padding": 0,
    "enabled": true,
    "stack_with_default": false
  }
}
```

### 2. Codex CLI (`~/.codex/config.toml`, v0.171.0+)

Merge the following into `~/.codex/config.toml` (see `examples/codex-config.toml`, replacing `YOUR_USERNAME` with your local username):
```toml
[features]
tui_extensions_statusline = true

[mcp_servers.ai_statusline]
command = "python3"
args = ["/Users/YOUR_USERNAME/dev/ai-statusline/statusline.py", "--mcp", "--order", "codex,agy"]

[tui]
status_line_provider = { server = "ai_statusline", tool = "get_statusline" }
```

## CLI Options

| Flag | Description |
| --- | --- |
| `--host auto\|agy\|codex` | Calling CLI host (default: `auto`) |
| `--order agy,codex` | Comma-separated display order |
| `--no-color` | Disable ANSI color output |
| `--mcp` | Run as a stdio MCP server for Codex `status_line_provider` |
| `--refresh-via-codexbar` | Opt-in: trigger non-blocking background refresh via `codexbar` when cache is stale |
| `--stale-seconds 300` | Cache staleness threshold in seconds for optional `codexbar` refresh (default: `300`) |

## Architecture & Adding a New Provider

Each AI CLI lives in its own self-contained module under `providers/` and is auto-discovered at startup:

```text
ai-statusline/
├── statusline.py            # CLI entrypoint
├── providers/
│   ├── __init__.py          # Auto-discovery registry & shared parsing helpers
│   ├── antigravity.py       # Antigravity CLI (`agy`) adapter
│   └── codex.py             # OpenAI Codex CLI (`codex`) adapter
├── lib/
│   ├── cache.py             # Atomic file-locked shared cache
│   ├── render.py            # ANSI & Codex UiTree renderers
│   └── mcp_server.py        # Codex MCP stdio server
└── examples/
```

To add a new provider (for example, `claude`), create `providers/claude.py` exporting `PROVIDER = ProviderSpec(id="claude", label="Claude", normalize=..., detect=...)`. No changes to `statusline.py`, `lib/cache.py`, or `lib/render.py` are needed.

## Debugging CLI Schema Changes

If any CLI updates its status line JSON payload in a future release, capture the raw payload with:

```bash
AI_STATUSLINE_DEBUG=1 ~/dev/ai-statusline/statusline.py --host agy
# Inspect ~/.cache/ai-statusline/last_agy.json (or last_codex.json)
```

Then update the corresponding adapter under `providers/`.
