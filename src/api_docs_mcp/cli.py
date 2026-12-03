"""`api-docs` command line."""
import argparse
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import __version__, core, installer

EPILOG = """\
examples:
  api-docs install                       connect to every AI agent found on this machine
  api-docs scan .                        list the endpoints in the current project
  api-docs generate . --format all       write Postman + SoapUI files into ./api-docs
  api-docs doctor                        check that everything is wired up
"""


def _targets(arg):
    if arg in (None, "auto"):
        return installer.detect()
    if arg == "all":
        return list(installer.TARGETS)
    names = [x.strip() for x in arg.split(",") if x.strip()]
    bad = [n for n in names if n not in installer.TARGETS]
    if bad:
        sys.exit(f"Unknown target(s): {', '.join(bad)}. Choose from: {', '.join(installer.TARGETS)}, all, auto")
    return names


def cmd_install(a):
    if a.print_config:
        t = a.print_config
        if t not in installer.TARGETS and t not in installer.PRINT_ONLY:
            sys.exit(f"Unknown target. Choose from: {', '.join(list(installer.TARGETS) + sorted(installer.PRINT_ONLY))}")
        print(installer.snippet(t))
        return
    targets = _targets(a.target)
    if not targets:
        print("No supported AI agent detected. Use --target (e.g. --target claude,cursor) or --print-config <agent>.")
        return
    print("Will configure:", ", ".join(installer.TARGETS[t][0] for t in targets))
    if not a.yes and input("Continue? [Y/n] ").strip().lower() in ("n", "no"):
        return
    print("\n".join(installer.install(targets, a.location)))
    print("\nRestart your agent. Then ask it: 'use api-docs to generate Postman and SoapUI files for this project'.")


def cmd_uninstall(a):
    print("\n".join(installer.uninstall(_targets(a.target if a.target else "all"), a.location)))


def _print_notes(data):
    for n in data["notes"]:
        print("note:", n)


def cmd_scan(a):
    data = core.collect(a.path, None, a.prefer, a.auto_index)
    _print_notes(data)
    print(f"{len(data['eps'])} endpoints (source: {data['kind']})")
    for e in data["eps"]:
        print(f"  {e['method']:<7} {e['path']}   [{e['folder']}]")
    if not data["eps"]:
        sys.exit(1)


def cmd_generate(a):
    data = core.collect(a.path, a.base_url, a.prefer, a.auto_index)
    _print_notes(data)
    if not data["eps"]:
        sys.exit("No endpoints found.")
    name = a.name or data["title"]
    default_out = (Path(a.path) if Path(a.path).is_dir() else Path.cwd()) / "api-docs"
    out = Path(a.out) if a.out else default_out
    files = []
    if a.format in ("postman", "all"):
        variables = dict(pair.split('=', 1) for pair in (getattr(a, 'env_var', None) or []))
        files += core.write_postman(data, name, out, variables)
    if a.format in ("soapui", "all"):
        files.append(core.write_soapui(data, name, out))
    print(f"{len(data['eps'])} endpoints (source: {data['kind']}) ->")
    print("\n".join("  " + f for f in files))


def cmd_doctor(a):
    print(f"api-docs {__version__}  python {sys.version.split()[0]}")
    cmd, args = installer.server_command()
    print(f"server command : {cmd} {' '.join(args)}")
    cg = shutil.which("codegraph")
    if cg:
        v = subprocess.run([cg, "version"], capture_output=True, text=True).stdout.strip()
        print(f"codegraph      : {cg} ({v})")
    else:
        print("codegraph      : not found (optional, install: https://github.com/colbymchenry/codegraph)")
    root = Path(a.path).resolve()
    db = root / ".codegraph/codegraph.db"
    if db.exists():
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            n = c.execute("select count(*) from nodes where kind='route'").fetchone()[0]
            print(f"project index  : {db} ({n} route nodes)")
        except sqlite3.Error as e:
            print(f"project index  : {db} (unreadable: {e})")
    else:
        print(f"project index  : none in {root}  -> run `codegraph init` there")
    print("agents:")
    for t, spec in installer.TARGETS.items():
        state = "configured" if installer.configured(t) else ("detected, not configured" if spec[3]() else "not found")
        print(f"  {spec[0]:<15} {state}")


def cmd_serve(a):
    from .server import run
    run()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="api-docs", description="Generate Postman and SoapUI files from your API project, "
                                 "for you or for your AI agent (MCP).", epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", "--version", action="version", version=f"api-docs {__version__}")
    sub = ap.add_subparsers(dest="cmd", metavar="<command>")

    p = sub.add_parser("install", help="connect the MCP server to your AI agents")
    p.add_argument("--target", help="auto (default), all, or csv: " + ",".join(installer.TARGETS))
    p.add_argument("--location", choices=["global", "local"], default="global",
                   help="global (default) or this project only (claude, cursor, gemini)")
    p.add_argument("--yes", "-y", action="store_true", help="no prompts")
    p.add_argument("--print-config", metavar="AGENT", help="print the config snippet for one agent and exit")
    p.set_defaults(fn=cmd_install)

    p = sub.add_parser("uninstall", help="remove the MCP server from your AI agents")
    p.add_argument("--target")
    p.add_argument("--location", choices=["global", "local"], default="global")
    p.set_defaults(fn=cmd_uninstall)

    def common(p):
        p.add_argument("path", nargs="?", default=".", help="project folder, OpenAPI file or URL (default: .)")
        p.add_argument("--prefer", default="auto", choices=["auto", "codegraph", "openapi", "scan"],
                       help="endpoint source (default: auto = CodeGraph > OpenAPI > scan)")
        p.add_argument("--auto-index", action="store_true", help="run `codegraph init -i` if there is no index")

    p = sub.add_parser("scan", help="list endpoints found in a project")
    common(p)
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("generate", help="write Postman / SoapUI files")
    common(p)
    p.add_argument("--format", choices=["postman", "soapui", "all"], default="all")
    p.add_argument("--out", help="output folder (default: <project>/api-docs)")
    p.add_argument("--name", help="collection / project name")
    p.add_argument("--env-var", action="append", metavar="KEY=VALUE", help="add a Postman environment variable (repeatable; nonsecret defaults only)")
    p.add_argument("--base-url", help="e.g. http://localhost:8000")
    p.set_defaults(fn=cmd_generate)

    p = sub.add_parser("doctor", help="check installation, CodeGraph and agent wiring")
    p.add_argument("path", nargs="?", default=".")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("serve", help="run the MCP server over stdio (agents start this themselves)")
    p.set_defaults(fn=cmd_serve)

    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return
    try:
        a.fn(a)
    except (FileNotFoundError, ValueError, OSError) as e:
        sys.exit(f"error: {e}")
