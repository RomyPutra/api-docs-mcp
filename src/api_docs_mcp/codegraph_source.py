"""
Read API endpoints from a CodeGraph index (.codegraph/codegraph.db) instead of scanning files ourselves.

CodeGraph (github.com/colbymchenry/codegraph) already resolves framework routes (Laravel, ASP.NET, CodeIgniter 3,
Spring, Django, ...) into `route` nodes with a `references` edge to the handler method. We read those, then read the
handler source it points to, to build query params / request-body examples (C# DTOs, Laravel FormRequest rules).

We open the SQLite file read-only. The schema is CodeGraph-internal, so every DB access is wrapped: on any
error the caller falls back to OpenAPI / own scanners.
"""
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

BODY_METHODS = {"POST", "PUT", "PATCH"}
HTTP = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

CS_SCALARS = {"string": "string", "char": "a", "int": 0, "long": 0, "short": 0, "byte": 0, "uint": 0, "ulong": 0,
              "decimal": 0.0, "double": 0.0, "float": 0.0, "bool": True, "boolean": True,
              "datetime": "2024-01-01T00:00:00Z", "datetimeoffset": "2024-01-01T00:00:00Z",
              "dateonly": "2024-01-01", "guid": "00000000-0000-0000-0000-000000000000", "object": {}}
CS_SKIP = {"cancellationtoken", "httprequest", "httpcontext", "claimsprincipal", "iformfile", "iformfilecollection"}
CS_LIST = re.compile(r"^(?:List|IList|IEnumerable|ICollection|IReadOnlyList|IReadOnlyCollection|HashSet)<(.+)>$")


# ----------------------------------------------------------------------------- small helpers
def _split_top(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "<([{":
            depth += 1
        elif ch in ">)]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [x.strip() for x in out if x.strip()]


def _paren_args(text, name):
    """Text inside the first `name( ... )`, parentheses balanced."""
    m = re.search(rf"\b{re.escape(name)}\s*\(", text)
    if not m:
        return ""
    i, depth = m.end(), 1
    start = i
    while i < len(text) and depth:
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
    return text[start:i - 1]


def _humanize(name):
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return re.sub(r"[_\-]+", " ", name).strip().title()


def _norm_path(path):
    path = re.sub(r"\{(\w+)(?::[^}]*)?\??\}", r"{\1}", path)  # {id:int} {id?} -> {id}
    path = re.sub(r"/{2,}", "/", path)
    return path if path.startswith("/") else "/" + path


class _Graph:
    def __init__(self, root: Path):
        self.root = root
        self.db = sqlite3.connect(f"file:{root / '.codegraph' / 'codegraph.db'}?mode=ro", uri=True, timeout=5)
        self._files, self._cls = {}, {}

    def lines(self, file_path):
        if file_path not in self._files:
            try:
                self._files[file_path] = (self.root / file_path).read_text(encoding="utf-8-sig",
                                                                          errors="ignore").splitlines()
            except OSError:
                self._files[file_path] = []
        return self._files[file_path]

    def source(self, file_path, start, end):
        return "\n".join(self.lines(file_path)[max(start - 1, 0):end])

    def routes(self):
        for table, required in (("nodes", {"id", "name", "file_path", "kind", "qualified_name", "start_line", "end_line", "language"}),
                                ("edges", {"source", "target", "kind"})):
            columns = {row[1] for row in self.db.execute(f"pragma table_info({table})")}
            if not required <= columns:
                raise sqlite3.DatabaseError(f"unsupported CodeGraph schema: missing {table} columns {sorted(required - columns)}")
        return self.db.execute("select id, name, file_path from nodes where kind='route' order by file_path, start_line").fetchall()

    def handler(self, route_id):
        return self.db.execute(
            """select t.name, t.qualified_name, t.file_path, t.start_line, t.end_line, t.language
               from edges e join nodes t on t.id = e.target
               where e.source = ? and e.kind = 'references' and t.kind in ('method','function') limit 1""",
            (route_id,)).fetchone()

    def class_source(self, name):
        """Source text of the first class named `name` (without generics / namespace)."""
        name = name.split(".")[-1].split("\\")[-1].split("<")[0]
        if name not in self._cls:
            r = self.db.execute("select file_path, start_line, end_line from nodes where kind='class' and name=? limit 1",
                                (name,)).fetchone()
            self._cls[name] = self.source(*r) if r else None
        return self._cls[name]


# ----------------------------------------------------------------------------- C# (ASP.NET Core / Web API / .NET Framework)
def _cs_example(g, type_str, depth=0):
    t = type_str.strip().rstrip("?")
    low = t.lower()
    if low in CS_SCALARS:
        return CS_SCALARS[low]
    if t.endswith("[]"):
        return [_cs_example(g, t[:-2], depth + 1)]
    m = CS_LIST.match(t)
    if m:
        return [_cs_example(g, m.group(1), depth + 1)]
    if low.startswith(("dictionary<", "idictionary<")):
        return {}
    src = g.class_source(t) if depth < 4 else None
    if not src:
        return "string"  # enum or unknown type
    props = re.findall(r"public\s+(?:required\s+)?([\w<>\[\]\?,\.\s]+?)\s+(\w+)\s*\{\s*(?:get|set)", src)
    return {n: _cs_example(g, pt, depth + 1) for pt, n in props}


def _cs_params(g, ep, handler_src, handler_name):
    path_vars = {k.lower() for k in ep["path_vars"]}
    for raw in _split_top(_paren_args(handler_src, handler_name)):
        m = re.match(r"^(?P<attrs>(?:\[[^\]]*\]\s*)*)(?:(?:this|ref|out|in|params)\s+)?"
                     r"(?P<type>[\w\.<>\[\]\?,\s]+?)\s+(?P<name>\w+)(?:\s*=.*)?$", raw, re.S)
        if not m:
            continue
        attrs, ptype, pname = m["attrs"], m["type"].strip(), m["name"]
        low = ptype.lower().rstrip("?")
        if low in CS_SKIP or pname.lower() in path_vars or "FromRoute" in attrs or "FromServices" in attrs:
            continue
        if "FromHeader" in attrs:
            ep["headers"].append((pname, "string"))
        elif "FromBody" in attrs:
            ep["body"], ep["body_mode"] = _cs_example(g, ptype), "json"
        elif "FromForm" in attrs:
            ep["body"], ep["body_mode"] = _cs_example(g, ptype), "formdata"
        elif "FromQuery" in attrs or low in CS_SCALARS:
            ex = _cs_example(g, ptype)
            if isinstance(ex, dict):  # [FromQuery] SearchFilter filter -> expand its properties
                ep["query"] += [(k, str(v).lower() if isinstance(v, bool) else str(v)) for k, v in ex.items()
                                  if not isinstance(v, (dict, list))]
            else:
                ep["query"].append((pname, str(ex).lower() if isinstance(ex, bool) else str(ex)))
        elif ep["method"] in BODY_METHODS and g.class_source(ptype):  # [ApiController] infers [FromBody]
            ep["body"], ep["body_mode"] = _cs_example(g, ptype), "json"


# ----------------------------------------------------------------------------- PHP (Laravel / CodeIgniter)
PHP_PRIMS = {"int", "string", "float", "bool", "array", "mixed", "?int", "?string"}


def _php_rule_value(rule):
    r = rule.lower()
    for key, val in (("integer", 0), ("numeric", 0), ("boolean", True), ("email", "user@example.com"),
                     ("uuid", "00000000-0000-0000-0000-000000000000"), ("date", "2024-01-01"), ("array", []),
                     ("url", "https://example.com"), ("file", "file"), ("image", "file")):
        if key in r:
            return val
    return "string"


def _php_form_request_example(g, cls):
    src = g.class_source(cls)
    if not src or "function rules" not in src:
        return None
    body = src[src.index("function rules"):]
    out = {}
    for key, q, s, arr in re.findall(r"""['"]([\w\-\.\*]+)['"]\s*=>\s*(?:(['"])(.*?)\2|\[([^\]]*)\])""", body, re.S):
        if "." in key or "*" in key:
            continue
        out[key] = _php_rule_value(s or arr)
    return out or None


def _php_inline_validation_example(handler_src):
    """Infer basic placeholder fields from Laravel inline validation rules."""
    anchors = list(re.finditer(r"(?:->validate\s*\(|Validator::make\s*\()", handler_src))
    for anchor in anchors:
        start = handler_src.find("[", anchor.end())
        if start < 0:
            continue
        depth, quote, escaped, end = 0, None, False, None
        for i in range(start, len(handler_src)):
            ch = handler_src[i]
            if quote:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if end is None:
            continue
        rules_block = handler_src[start:end]
        fields = {}
        for key, quoted_rules, array_rules in re.findall(
                r"['\"]([\w.\-*]+)['\"]\s*=>\s*(?:['\"]([^'\"]*)['\"]|\[([^\]]*)\])",
                rules_block, re.S):
            if "." in key or "*" in key:
                continue
            rules = quoted_rules or array_rules
            fields[key] = _php_rule_value(rules)
        if fields:
            return fields
    return None


def _php_params(g, ep, handler_src, handler_name):
    path_vars = {k.lower() for k in ep["path_vars"]}
    for raw in _split_top(_paren_args(handler_src, handler_name)):
        m = re.match(r"^(?:(?P<type>[\w\\\|\?]+)\s+)?\$(?P<name>\w+)", raw)
        if not m or m["name"].lower() in path_vars:
            continue
        ptype = (m["type"] or "").split("\\")[-1]
        if ptype.lower() in PHP_PRIMS or not ptype:
            if ptype and ep["method"] not in BODY_METHODS:
                ep["query"].append((m["name"], "1" if "int" in ptype else "string"))
            continue
        ex = _php_form_request_example(g, ptype)
        if ex is not None:
            ep["body"], ep["body_mode"] = ex, "json"
        elif ptype == "Request" and ep["method"] in BODY_METHODS:
            ex = _php_inline_validation_example(handler_src)
            ep["body"], ep["body_mode"] = ex or {}, "json"


# ----------------------------------------------------------------------------- route node -> endpoint
def _expand(route_name):
    """Yield (method, path). Handles 'GET /x', and Laravel's single 'resource:<path>' node."""
    if route_name.startswith("resource:"):
        p = "/" + route_name[len("resource:"):].strip("/")
        yield from (("GET", p), ("POST", p), ("GET", p + "/{id}"), ("PUT", p + "/{id}"), ("DELETE", p + "/{id}"))
        return
    m = re.match(r"^([A-Za-z]+)\s+(\S.*)$", route_name)
    method, path = (m[1].upper(), m[2]) if m else ("GET", route_name)
    yield (method if method in HTTP else "GET"), path


def endpoints_from_codegraph(root: Path, notes: list, auto_index=False, sync=True):
    """Return endpoint dicts (same shape as core.py), or [] when CodeGraph can't be used."""
    db_file = root / ".codegraph" / "codegraph.db"
    cli = shutil.which("codegraph")
    if not db_file.exists():
        if auto_index and cli:
            try:
                r = subprocess.run([cli, "init", "-i", str(root)], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=600)
            except subprocess.TimeoutExpired:
                notes.append("codegraph init timed out after 600 seconds; falling back.")
                return []
            except OSError as e:
                notes.append(f"codegraph init could not be started ({e}); falling back.")
                return []
            if r.returncode != 0 or not db_file.exists():
                detail = (r.stderr or r.stdout or "no diagnostic output").strip()
                notes.append("codegraph init failed: " + detail[-200:])
                return []
            notes.append("Built CodeGraph index with `codegraph init -i`.")
        else:
            notes.append("No .codegraph/ index. Run `codegraph init` in the project (or pass auto_index=true) "
                         "for exact framework routes.")
            return []
    elif sync and cli:  # catch up on edits made while no CodeGraph watcher was running
        try:
            subprocess.run([cli, "sync", str(root)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        except (subprocess.SubprocessError, OSError):
            pass

    g = None
    try:
        g = _Graph(root)
        eps, seen = [], set()
        for rid, rname, rfile in g.routes():
            h = g.handler(rid)
            for method, path in _expand(rname):
                path = _norm_path(path)
                if (method, path) in seen:
                    continue
                seen.add((method, path))
                params = re.findall(r"{(\w+)}", path)
                ep = dict(method=method, path=path, query=[], headers=[], path_vars={p: "1" for p in params},
                          body=None, body_mode=None, desc="",
                          name=_humanize(h[0]) if h else f"{method} {path}",
                          folder=_humanize(h[1].split("::")[-2]) if h and "::" in h[1] and len(h[1].split("::")) > 1
                          else _humanize(Path(rfile).stem))
                if h:
                    hname, _, hfile, hs, he, lang = h
                    src = g.source(hfile, hs, he)
                    if lang == "csharp":
                        _cs_params(g, ep, src, hname)
                    elif lang == "php":
                        _php_params(g, ep, src, hname)
                if method in BODY_METHODS and ep["body"] is None:
                    ep["body"], ep["body_mode"] = {}, "json"
                eps.append(ep)
    except (sqlite3.Error, OSError) as e:
        notes.append(f"CodeGraph index could not be read ({e}); falling back.")
        return []
    finally:
        if g is not None:
            g.db.close()

    if eps:
        notes.append(f"Used CodeGraph index: {len(eps)} endpoints from route nodes.")
    else:
        notes.append("CodeGraph index has no route nodes (framework not detected?). Frameworks are detected from "
                     "project files such as composer.json/artisan (Laravel) or *.csproj (ASP.NET); after adding "
                     "them run `codegraph index --force`.")
    return eps
