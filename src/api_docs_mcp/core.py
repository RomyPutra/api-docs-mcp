"""Core: read endpoints (CodeGraph > OpenAPI > code scan) and build Postman collections / environments."""
import argparse
import ast
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from .soapui import build_soapui_project

SCHEMA_URL = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
HTTP = {"get", "post", "put", "patch", "delete", "head", "options"}
BODY_METHODS = {"post", "put", "patch"}
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist",
             "build", ".codegraph", ".idea", ".vscode", "site-packages", "tests", "test"}
SPEC_NAMES = ["openapi.json", "swagger.json", "openapi.yaml", "openapi.yml",
              "swagger.yaml", "swagger.yml"]
MAX_SPEC_BYTES = 10 * 1024 * 1024


# --------------------------------------------------------------------------- helpers
def iter_files(root: Path, *exts):
    for parent, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and d != "vendor")
        for name in sorted(files):
            p = Path(parent, name)
            if p.suffix in exts and p.suffix.lower() != ".zip" and not p.is_symlink():
                yield p


def humanize(name: str) -> str:
    return re.sub(r"[_\-]+", " ", name).strip().title()


def load_spec_text(text: str, hint: str = ""):
    if hint.endswith((".yaml", ".yml")) or not text.lstrip().startswith(("{", "[")):
        try:
            import yaml
        except ImportError:
            sys.exit("YAML spec needs PyYAML: pip install pyyaml")
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("OpenAPI specification must contain a top-level object.")
    return data


def fetch_spec_url(url: str):
    """Fetch a bounded OpenAPI document over HTTP(S), rejecting other schemes."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("OpenAPI URL must be an absolute HTTP or HTTPS URL.")
    request = urllib.request.Request(url, headers={"User-Agent": "api-docs-mcp"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme not in ("http", "https") or not final.netloc:
                raise ValueError("OpenAPI URL redirected to a non-HTTP(S) address.")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_SPEC_BYTES:
                raise ValueError(f"OpenAPI document exceeds the {MAX_SPEC_BYTES}-byte size limit.")
            payload = response.read(MAX_SPEC_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Could not fetch OpenAPI URL (HTTP {exc.code}).") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"Could not fetch OpenAPI URL: {exc.reason}") from exc
    if len(payload) > MAX_SPEC_BYTES:
        raise ValueError(f"OpenAPI document exceeds the {MAX_SPEC_BYTES}-byte size limit.")
    return payload.decode("utf-8")


# --------------------------------------------------------------------------- OpenAPI
def resolve(spec, node):
    for _ in range(10):
        if isinstance(node, dict) and "$ref" in node:
            cur = spec
            for part in node["$ref"].lstrip("#/").split("/"):
                cur = cur.get(part.replace("~1", "/").replace("~0", "~"), {})
            node = cur
        else:
            break
    return node


def schema_example(spec, schema, depth=0):
    schema = resolve(spec, schema)
    if not isinstance(schema, dict) or depth > 5:
        return "string"
    for key in ("example", "default"):
        if key in schema:
            return schema[key]
    if schema.get("enum"):
        return schema["enum"][0]
    if "allOf" in schema:
        merged = {}
        for part in schema["allOf"]:
            ex = schema_example(spec, part, depth + 1)
            if isinstance(ex, dict):
                merged.update(ex)
        return merged
    for key in ("oneOf", "anyOf"):
        if schema.get(key):
            return schema_example(spec, schema[key][0], depth + 1)
    t = schema.get("type")
    if t == "object" or "properties" in schema:
        return {k: schema_example(spec, v, depth + 1)
                for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return [schema_example(spec, schema.get("items", {}), depth + 1)]
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    if t == "boolean":
        return True
    fmt = schema.get("format")
    return {"date-time": "2024-01-01T00:00:00Z", "date": "2024-01-01",
            "email": "user@example.com", "uuid": "00000000-0000-0000-0000-000000000000",
            "uri": "https://example.com"}.get(fmt, "string")


def endpoints_from_openapi(spec):
    if not isinstance(spec, dict):
        raise ValueError("OpenAPI specification must be an object.")
    paths = spec.get("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("OpenAPI `paths` must be an object.")
    eps = []
    for path, item in paths.items():
        item = resolve(spec, item)
        if not isinstance(item, dict):
            raise ValueError(f"OpenAPI path item for {path!r} must be an object.")
        shared = item.get("parameters", [])
        for method, op in item.items():
            if method.lower() not in HTTP or not isinstance(op, dict):
                continue
            ep = dict(method=method.upper(), path=path, query=[], headers=[], path_vars={},
                      body=None, body_mode=None,
                      name=op.get("summary") or op.get("operationId") or f"{method.upper()} {path}",
                      desc=op.get("description", ""),
                      folder=(op.get("tags") or ["default"])[0])
            for p in shared + op.get("parameters", []):
                p = resolve(spec, p)
                parameter_schema = p.get("schema")
                if parameter_schema is None:  # Swagger/OpenAPI 2 parameter shape
                    parameter_schema = {k: p[k] for k in ("type", "format", "items", "enum", "default", "example") if k in p}
                val = schema_example(spec, parameter_schema)
                val = p.get("example", val)
                where = p.get("in")
                if where == "path":
                    ep["path_vars"][p["name"]] = str(val)
                elif where == "query":
                    ep["query"].append((p["name"], str(val)))
                elif where == "header":
                    ep["headers"].append((p["name"], str(val)))
            rb = resolve(spec, op.get("requestBody", {}))
            content = rb.get("content", {}) if rb else {}
            for ctype, mode in (("application/json", "json"),
                                ("multipart/form-data", "formdata"),
                                ("application/x-www-form-urlencoded", "urlencoded")):
                if ctype in content:
                    ep["body"] = schema_example(spec, content[ctype].get("schema", {}))
                    ep["body_mode"] = mode
                    break
            else:
                if content:  # any other json-like type
                    first = next(iter(content.values()))
                    ep["body"] = schema_example(spec, first.get("schema", {}))
                    ep["body_mode"] = "json"
            eps.append(ep)
    return eps


def auth_from_openapi(spec):
    schemes = (spec.get("components", {}) or {}).get("securitySchemes", {}) or \
        spec.get("securityDefinitions", {}) or {}
    for s in schemes.values():
        s = resolve(spec, s)
        if s.get("type") in ("oauth2",) or (s.get("type") == "http" and s.get("scheme") == "bearer"):
            return {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}]}
        if s.get("type") == "apiKey" and s.get("in") == "header":
            return {"type": "apikey", "apikey": [
                {"key": "key", "value": s.get("name", "X-API-Key"), "type": "string"},
                {"key": "value", "value": "{{token}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"}]}
    return None


def base_url_from_openapi(spec):
    """Return a concrete OpenAPI/Swagger base URL when the spec defines one."""
    servers = spec.get("servers") or []
    if servers:
        server_url = servers[0].get("url", "")
        if server_url.startswith(("http://", "https://")):
            return server_url.rstrip("/")
    host = spec.get("host")
    if host:
        schemes = spec.get("schemes") or ["https"]
        scheme = next((s for s in schemes if s in ("http", "https")), "https")
        return f"{scheme}://{host}{spec.get('basePath', '')}".rstrip("/")
    return "http://localhost:8000"


# --------------------------------------------------------------------------- Python scan
SCALARS = {"str": "string", "int": 0, "float": 0.0, "bool": True, "bytes": "string",
           "datetime": "2024-01-01T00:00:00Z", "date": "2024-01-01", "UUID": "00000000-0000-0000-0000-000000000000",
           "EmailStr": "user@example.com", "Any": "string"}


def ann_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def ann_example(a, classes, depth=0):
    if a is None or depth > 4:
        return "string"
    if isinstance(a, ast.Constant) and isinstance(a.value, str):  # forward ref
        return ann_example(ast.Name(id=a.value), classes, depth + 1)
    if isinstance(a, ast.BinOp):  # X | None
        for side in (a.left, a.right):
            if not (isinstance(side, ast.Constant) and side.value is None):
                return ann_example(side, classes, depth + 1)
    n = ann_name(a)
    if n in SCALARS:
        return SCALARS[n]
    if n in classes:
        return {k: ann_example(v, classes, depth + 1) for k, v in classes[n].items()}
    if isinstance(a, ast.Subscript):
        base, sl = ann_name(a.value), a.slice
        if base in ("List", "list", "Set", "set", "Sequence", "Tuple", "tuple"):
            inner = sl.elts[0] if isinstance(sl, ast.Tuple) else sl
            return [ann_example(inner, classes, depth + 1)]
        if base in ("Dict", "dict", "Mapping"):
            return {}
        if base in ("Optional", "Annotated", "Union"):
            inner = sl.elts[0] if isinstance(sl, ast.Tuple) else sl
            return ann_example(inner, classes, depth + 1)
    return "string"


def const_str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def scan_python(root: Path):
    trees, classes = {}, {}
    for f in iter_files(root, ".py"):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        trees[f] = tree
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef):
                fields = {b.target.id: b.annotation for b in n.body
                          if isinstance(b, ast.AnnAssign) and isinstance(b.target, ast.Name)}
                if fields:
                    classes[n.name] = fields

    eps = []
    for f, tree in trees.items():
        prefixes = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and \
                    ann_name(n.value.func) in ("APIRouter", "Blueprint", "Flask", "FastAPI"):
                pre = ""
                for kw in n.value.keywords:
                    if kw.arg in ("prefix", "url_prefix"):
                        pre = const_str(kw.value) or ""
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        prefixes[t.id] = pre

        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for d in fn.decorator_list:
                if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)):
                    continue
                attr = d.func.attr.lower()
                obj = d.func.value.id if isinstance(d.func.value, ast.Name) else ""
                path = const_str(d.args[0]) if d.args else None
                if path is None:
                    for kw in d.keywords:
                        if kw.arg in ("path", "rule"):
                            path = const_str(kw.value)
                if path is None:
                    continue
                if attr in HTTP:
                    methods = [attr]
                elif attr == "route":
                    methods = ["get"]
                    for kw in d.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods = [const_str(e).lower() for e in kw.value.elts if const_str(e)]
                else:
                    continue
                full = (prefixes.get(obj, "") + path)
                full = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", full)  # flask <int:id> -> {id}
                path_params = set(re.findall(r"{(\w+)}", full))
                doc = (ast.get_docstring(fn) or "").strip()
                for m in methods:
                    ep = dict(method=m.upper(), path=full or "/", query=[], headers=[],
                              path_vars={p: "1" for p in path_params}, body=None, body_mode=None,
                              name=humanize(fn.name), desc=doc, folder=humanize(f.stem))
                    args = fn.args.args + fn.args.kwonlyargs
                    defaults = [None] * (len(fn.args.args) - len(fn.args.defaults)) + list(fn.args.defaults) \
                        + list(fn.args.kw_defaults)
                    for arg, default in zip(args, defaults):
                        if arg.arg in ("self", "cls", "request", "response", "db", "session") or arg.arg in path_params:
                            continue
                        if isinstance(default, ast.Call) and ann_name(default.func) in ("Depends", "Security"):
                            continue
                        n = ann_name(arg.annotation) if arg.annotation else None
                        if n in classes and m in BODY_METHODS:
                            ep["body"], ep["body_mode"] = ann_example(arg.annotation, classes), "json"
                        elif n in SCALARS or (n is None and arg.annotation is None and attr in HTTP):
                            ep["query"].append((arg.arg, str(SCALARS.get(n, "string"))))
                    if m in BODY_METHODS and ep["body"] is None and attr == "route":
                        ep["body"], ep["body_mode"] = {}, "json"
                    eps.append(ep)
    return eps


# --------------------------------------------------------------------------- Node scan
def scan_node(root: Path):
    eps = []
    express = re.compile(r"""\b(?:app|router|[A-Za-z]*Router)\.(get|post|put|patch|delete)\(\s*['"`]([^'"`]+)['"`]""")
    ctrl = re.compile(r"""@Controller\(\s*['"`]?([^'"`)]*)['"`]?\s*\)""")
    nest = re.compile(r"""@(Get|Post|Put|Patch|Delete)\(\s*(?:['"`]([^'"`]*)['"`])?\s*\)""")
    for f in iter_files(root, ".js", ".ts", ".mjs", ".cjs"):
        text = f.read_text(encoding="utf-8", errors="ignore")
        found = []
        for m in express.finditer(text):
            if '${' not in m.group(2):  # Express template expressions aren't literal paths
                found.append((m.group(1), m.group(2)))
        cm = ctrl.search(text)
        if cm is not None:
            for m in nest.finditer(text):
                found.append((m.group(1).lower(), "/" + cm.group(1).strip("/") + "/" + (m.group(2) or "")))
        for method, path in found:
            path = re.sub(r"/{2,}", "/", path).rstrip("/") or "/"
            path = re.sub(r":(\w+)", r"{\1}", path)  # :id -> {id}
            params = re.findall(r"{(\w+)}", path)
            eps.append(dict(method=method.upper(), path=path, query=[], headers=[],
                            path_vars={p: "1" for p in params},
                            body={} if method in BODY_METHODS else None,
                            body_mode="json" if method in BODY_METHODS else None,
                            name=f"{method.upper()} {path}", desc="", folder=humanize(f.stem)))
    return eps


# --------------------------------------------------------------------------- Postman builders
def build_item(ep):
    segs = [s for s in ep["path"].strip("/").split("/") if s]
    segs = [f":{s[1:-1]}" if re.fullmatch(r"{\w+}", s) else s for s in segs]
    raw = "{{base_url}}/" + "/".join(segs)
    url = {"raw": raw, "host": ["{{base_url}}"], "path": segs}
    if ep["query"]:
        url["query"] = [{"key": k, "value": v} for k, v in ep["query"]]
        url["raw"] += "?" + "&".join(f"{k}={v}" for k, v in ep["query"])
    if ep["path_vars"]:
        url["variable"] = [{"key": k, "value": v} for k, v in ep["path_vars"].items()]
    req = {"method": ep["method"], "header": [{"key": k, "value": v} for k, v in ep["headers"]],
           "url": url, "description": ep["desc"]}
    mode = ep["body_mode"]
    if ep["body"] is not None:
        if mode == "json":
            req["header"].append({"key": "Content-Type", "value": "application/json"})
            body = {"mode": "raw", "raw": json.dumps(ep["body"], indent=2),
                           "options": {"raw": {"language": "json"}}}
            if ep["body"] == {} and ep["method"].lower() in BODY_METHODS:
                body["description"] = (
                    "Placeholder only: endpoint input fields could not be inferred from the available source. "
                    "Replace this object with the API's required fields before sending."
                )
            req["body"] = body
        else:
            body = ep["body"] if isinstance(ep["body"], dict) else {}
            req["body"] = {"mode": mode, mode: [{"key": k, "value": str(v), "type": "text"}
                                                  for k, v in body.items()]}
    return {
        "name": ep["name"],
        "request": req,
        "response": [],
        "event": [{
            "listen": "test",
            "script": {
                "type": "text/javascript",
                "exec": [
                    'pm.test("Response status is successful", function () {',
                    "  pm.expect(pm.response.code).to.be.within(200, 399);",
                    "});",
                    "var responseBody;",
                    "try { responseBody = pm.response.json(); } catch (e) { responseBody = null; }",
                    "if (responseBody && responseBody.data && responseBody.data.token) {",
                    '  pm.environment.set("token", String(responseBody.data.token));',
                    "}",
                ],
            },
        }],
    }


def build_collection(name, eps, auth):
    folders = {}
    for ep in eps:
        folders.setdefault(ep["folder"], []).append(build_item(ep))
    col = {"info": {"_postman_id": str(uuid.uuid4()), "name": name, "schema": SCHEMA_URL},
           "item": [{"name": k, "item": sorted(v, key=lambda i: i["name"])} for k, v in sorted(folders.items())],
           "variable": [{"key": "base_url", "value": "{{base_url}}"}]}
    # Source-code route indexes cannot reliably infer authentication middleware.
    # Use the companion secret token variable for those sources, and keep OpenAPI's
    # explicitly-declared auth behavior when it is available.
    if auth:
        col["auth"] = auth
    return col


def build_environment(name, base_url, extra_vars):
    values = [{"key": "base_url", "value": base_url, "type": "default", "enabled": True},
              {"key": "token", "value": "", "type": "secret", "enabled": True}]
    values += [{"key": k, "value": v, "type": "default", "enabled": True} for k, v in extra_vars.items()]
    return {"id": str(uuid.uuid4()), "name": f"{name} - Local", "values": values,
            "_postman_variable_scope": "environment"}


# --------------------------------------------------------------------------- collect / main
def _find_spec(root, notes):
    for p in iter_files(root, ".json", ".yaml", ".yml"):
        if p.name in SPEC_NAMES:
            notes.append(f"Used OpenAPI spec: {p}")
            return load_spec_text(p.read_text(encoding="utf-8"), p.name)
    return None


def collect(source, base_url=None, prefer="auto", auto_index=False):
    """Read a project folder / spec file / spec URL.
    prefer: auto (CodeGraph > OpenAPI file > code scan) | codegraph | openapi | scan.
    Returns dict: title, eps, auth, base_url, kind, notes."""
    from .codegraph_source import endpoints_from_codegraph
    notes, spec, root, eps, auth, kind = [], None, None, [], None, None
    if source.startswith(("http://", "https://")):
        spec = load_spec_text(fetch_spec_url(source), source)
    else:
        src = Path(source).expanduser().resolve()
        if src.is_file():
            spec = load_spec_text(src.read_text(encoding="utf-8"), src.name)
        elif src.is_dir():
            root = src
        else:
            raise FileNotFoundError(f"Not found: {source}")

    if root is not None and prefer in ("auto", "codegraph"):
        eps = endpoints_from_codegraph(root, notes, auto_index)
        kind, title = ("codegraph", root.name) if eps else (None, None)
    if not eps and root is not None and prefer in ("auto", "openapi"):
        spec = _find_spec(root, notes)

    if spec and not eps:
        eps, auth, kind = endpoints_from_openapi(spec), auth_from_openapi(spec), "openapi"
        title = spec.get("info", {}).get("title", "API")
        base = base_url or base_url_from_openapi(spec)
    elif not eps:
        if root is None:
            raise ValueError("Could not read endpoints from the spec.")
        title, kind = root.name, "scan"
        eps = scan_python(root) + scan_node(root)
        notes.append("Used static code scan (no CodeGraph routes / OpenAPI spec). Router prefixes added via "
                     "include_router()/app.use() are NOT resolved; verify paths.")
    if kind in ("codegraph", "scan"):
        base = base_url or "http://localhost:8000"
    return dict(title=title, eps=[normalize_endpoint(ep) for ep in eps], auth=auth, base_url=base, kind=kind, notes=notes)


def normalize_endpoint(ep):
    """Validate the shared renderer contract for every discovery backend."""
    for key in ("method", "path", "folder", "name"):
        if not isinstance(ep.get(key), str) or not ep[key]:
            raise ValueError(f"Endpoint requires a nonempty {key}")
    if ep['method'].lower() not in HTTP or not ep['path'].startswith('/'):
        raise ValueError(f"Invalid endpoint: {ep['method']} {ep['path']}")
    result = dict(ep, method=ep['method'].upper())
    for key in ('headers', 'query'):
        pairs = ep.get(key, [])
        if not isinstance(pairs, list) or not all(isinstance(p, (list, tuple)) and len(p) == 2 for p in pairs):
            raise ValueError(f"Endpoint {key} must be a list of pairs")
        result[key] = [(str(k), str(v)) for k, v in pairs]
    if not isinstance(ep.get('path_vars', {}), dict):
        raise ValueError('Endpoint path_vars must be an object')
    result.update(path_vars={str(k): str(v) for k, v in ep.get('path_vars', {}).items()},
                  desc=ep.get('desc') or '', body=ep.get('body'), body_mode=ep.get('body_mode'))
    if result['body'] is not None and result['body_mode'] not in ('json', 'urlencoded', 'formdata'):
        raise ValueError('Unsupported endpoint body mode')
    return result


def slugify(name):
    return re.sub(r"[^\w\-]+", "_", name).strip("_").lower()


def write_postman(data, name, out: Path, extra_vars=None):
    extra_vars = extra_vars or {}
    if any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) or key in ('base_url', 'token') for key in extra_vars):
        raise ValueError('Extra environment variables require identifiers other than base_url and token')
    out.mkdir(parents=True, exist_ok=True)
    slug = slugify(name)
    if not slug:
        raise ValueError("Name must contain at least one letter or number.")
    c, e = out / f"{slug}.postman_collection.json", out / f"{slug}.postman_environment.json"
    auth = data["auth"]
    if auth is None and data["kind"] in ("codegraph", "scan"):
        auth = {"type": "bearer", "bearer": [
            {"key": "token", "value": "{{token}}", "type": "string"}
        ]}
    _write_text_atomic(c, json.dumps(build_collection(name, data["eps"], auth), indent=2))
    _write_text_atomic(e, json.dumps(build_environment(name, data["base_url"], extra_vars), indent=2))
    return [str(c), str(e)]


def write_soapui(data, name, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    slug = slugify(name)
    if not slug:
        raise ValueError("Name must contain at least one letter or number.")
    f = out / f"{slug}-soapui-project.xml"
    _write_text_atomic(f, build_soapui_project(name, data["eps"], data["base_url"], data["auth"]))
    return str(f)


def _write_text_atomic(path: Path, text: str):
    """Write UTF-8 text by replacing the destination only after a complete write."""
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as f:
            temp_name = f.name
            f.write(text)
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
