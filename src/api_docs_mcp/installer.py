"""Wire the api-docs MCP server into AI agents' config files (and remove it again)."""
import json
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path

NAME = "api-docs"


def server_command():
    """Command an agent should run. Prefer the installed console script, else this interpreter."""
    exe = shutil.which("api-docs")
    return (exe, ["serve"]) if exe else (sys.executable, ["-m", "api_docs_mcp", "serve"])


def _home():
    return Path.home()


def _claude_desktop():
    h, s = _home(), platform.system()
    if s == "Darwin":
        return h / "Library/Application Support/Claude/claude_desktop_config.json"
    if s == "Windows":
        return Path(os.environ.get("APPDATA", h / "AppData/Roaming")) / "Claude/claude_desktop_config.json"
    return h / ".config/Claude/claude_desktop_config.json"


def _plain(cmd, args):
    return {"command": cmd, "args": args}


def _stdio(cmd, args):
    return {"type": "stdio", "command": cmd, "args": args}


# id -> (label, global path, local path or None, detect fn, entry builder)
TARGETS = {
    "claude": ("Claude Code", lambda: _home() / ".claude.json", lambda: Path.cwd() / ".mcp.json",
               lambda: (_home() / ".claude.json").exists() or (_home() / ".claude").exists() or shutil.which("claude"),
               _stdio),
    "cursor": ("Cursor", lambda: _home() / ".cursor/mcp.json", lambda: Path.cwd() / ".cursor/mcp.json",
               lambda: (_home() / ".cursor").exists(), _plain),
    "claude-desktop": ("Claude Desktop", _claude_desktop, None,
                       lambda: _claude_desktop().parent.exists(), _plain),
    "windsurf": ("Windsurf", lambda: _home() / ".codeium/windsurf/mcp_config.json", None,
                 lambda: (_home() / ".codeium/windsurf").exists(), _plain),
    "gemini": ("Gemini CLI", lambda: _home() / ".gemini/settings.json", lambda: Path.cwd() / ".gemini/settings.json",
               lambda: (_home() / ".gemini").exists(), _plain),
}
PRINT_ONLY = {"codex"}  # TOML config: we print the snippet instead of editing the file


def detect():
    return [t for t, spec in TARGETS.items() if spec[3]()]


def snippet(target):
    cmd, args = server_command()
    if target == "codex":
        a = ", ".join(json.dumps(x) for x in args)
        return f'# add to ~/.codex/config.toml\n[mcp_servers.{NAME}]\ncommand = {json.dumps(cmd)}\nargs = [{a}]\n'
    return json.dumps({"mcpServers": {NAME: TARGETS[target][4](cmd, args)}}, indent=2)


def _path(target, location):
    label, g, l, _, _ = TARGETS[target]
    if location == "local":
        if l is None:
            raise ValueError(f"{label} has no project-local config; use --location global")
        return l()
    return g()


def _load(path: Path):
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return {}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"MCP config must contain a JSON object: {path}")
    return data


def _save(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_name(path.name + ".api-docs.bak")
        if not bak.exists():
            shutil.copy2(path, bak)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as f:
            temp_name = f.name
            f.write(json.dumps(data, indent=2) + "\n")
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def install(targets, location="global"):
    cmd, args = server_command()
    out = []
    for t in targets:
        label = TARGETS[t][0]
        try:
            p = _path(t, location)
            data = _load(p)
            data.setdefault("mcpServers", {})[NAME] = TARGETS[t][4](cmd, args)
            _save(p, data)
            out.append(f"  ok   {label}: {p}")
        except (ValueError, OSError, json.JSONDecodeError) as e:
            out.append(f"  FAIL {label}: {e}  (use `api-docs install --print-config {t}` and add it by hand)")
    return out


def uninstall(targets, location="global"):
    out = []
    for t in targets:
        label = TARGETS[t][0]
        try:
            p = _path(t, location)
            if not p.exists():
                continue
            data = _load(p)
            if NAME in data.get("mcpServers", {}):
                del data["mcpServers"][NAME]
                _save(p, data)
                out.append(f"  removed from {label}: {p}")
        except (ValueError, OSError, json.JSONDecodeError) as e:
            out.append(f"  FAIL {label}: {e}")
    return out or ["  nothing to remove"]


def configured(target, location="global"):
    try:
        return NAME in _load(_path(target, location)).get("mcpServers", {})
    except (ValueError, OSError, json.JSONDecodeError):
        return False
