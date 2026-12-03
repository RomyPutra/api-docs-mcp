"""MCP server (stdio). Started by your AI agent via `api-docs serve`; never print to stdout here."""
import logging
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import core

INSTRUCTIONS = """\
api-docs turns an API project into Postman and SoapUI test assets.
- When the user wants a Postman collection/environment or a SoapUI project, call generate_all (or generate_postman /
  generate_soapui) with the ABSOLUTE project path as `source`. Do not hand-write these files.
- Use scan_api_project first when the user only wants to know which endpoints exist.
- Endpoints come from the project's CodeGraph index (.codegraph/) when present, else an OpenAPI file, else a code scan.
  If the result notes say there is no index, tell the user to run `codegraph init` or retry with auto_index=true.
- Read the `notes` field of every result and mention anything that affects accuracy.
- The output tools write files under `out_dir` (default: <project>/api-docs); scan_api_project writes nothing.
- SoapUI output is a REST project, not a SOAP/WSDL project. Never imply WSDL support.
"""

mcp = FastMCP("api-docs", instructions=INSTRUCTIONS)


def _load(source, base_url, prefer, auto_index):
    data = core.collect(source, base_url, prefer, auto_index)
    logging.getLogger('api_docs_mcp').info('event=discovery source_kind=%s endpoints=%d', data['kind'], len(data['eps']))
    if not data["eps"]:
        raise ValueError("No endpoints found. " + " ".join(data["notes"]) +
                         " Otherwise point `source` at an openapi.json file/URL.")
    return data


def _out_dir(source, out_dir):
    if out_dir:
        return Path(out_dir).expanduser().resolve()
    p = Path(source).expanduser()
    return (p if p.is_dir() else Path.cwd()) / "api-docs"


@mcp.tool()
def scan_api_project(source: str, prefer: str = "auto", auto_index: bool = False) -> dict:
    """List all API endpoints found in a project folder, OpenAPI file, or OpenAPI URL. Writes nothing.

    source: absolute path to the project root / openapi.json|yaml, or http(s) URL of a spec.
    prefer: auto (CodeGraph index > OpenAPI file > code scan) | codegraph | openapi | scan.
    auto_index: if the project has no .codegraph/ index and the `codegraph` CLI is installed, run `codegraph init -i`.
    """
    data = _load(source, None, prefer, auto_index)
    return {"title": data["title"], "source_kind": data["kind"], "base_url": data["base_url"],
            "count": len(data["eps"]), "notes": data["notes"],
            "endpoints": [f'{e["method"]} {e["path"]}  [{e["folder"]}]' for e in data["eps"]]}


@mcp.tool()
def generate_postman(source: str, out_dir: str = "", name: str = "", base_url: str = "",
                     prefer: str = "auto", auto_index: bool = False, env_vars: dict[str, str] | None = None) -> dict:
    """Generate a Postman collection (v2.1) and environment JSON from an API project.

    out_dir: where to write files (default: <project>/api-docs). base_url: e.g. http://localhost:8000.
    """
    data = _load(source, base_url or None, prefer, auto_index)
    files = core.write_postman(data, name or data["title"], _out_dir(source, out_dir), env_vars)
    return {"files": files, "endpoints": len(data["eps"]), "source_kind": data["kind"], "notes": data["notes"]}


@mcp.tool()
def generate_soapui(source: str, out_dir: str = "", name: str = "", base_url: str = "",
                    prefer: str = "auto", auto_index: bool = False) -> dict:
    """Write a SoapUI REST project XML from an API project; SOAP/WSDL services are not supported."""
    data = _load(source, base_url or None, prefer, auto_index)
    f = core.write_soapui(data, name or data["title"], _out_dir(source, out_dir))
    return {"files": [f], "endpoints": len(data["eps"]), "source_kind": data["kind"], "notes": data["notes"]}


@mcp.tool()
def generate_all(source: str, out_dir: str = "", name: str = "", base_url: str = "",
                 prefer: str = "auto", auto_index: bool = False, env_vars: dict[str, str] | None = None) -> dict:
    """Write a Postman collection, environment, and SoapUI REST project in one call."""
    data = _load(source, base_url or None, prefer, auto_index)
    n, out = name or data["title"], _out_dir(source, out_dir)
    files = core.write_postman(data, n, out, env_vars) + [core.write_soapui(data, n, out)]
    return {"files": files, "endpoints": len(data["eps"]), "source_kind": data["kind"], "notes": data["notes"]}


def run():
    if os.environ.get('API_DOCS_DEBUG') == '1':
        logger = logging.getLogger('api_docs_mcp')
        logger.addHandler(logging.StreamHandler())  # stderr; never log input paths or credentials
        logger.setLevel(logging.INFO)
        logger.propagate = False
    mcp.run()  # stdio transport
