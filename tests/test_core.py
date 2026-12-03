import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
import subprocess
from pathlib import Path
from unittest.mock import patch

from api_docs_mcp import core
from api_docs_mcp.soapui import CON


class CoreGenerationTests(unittest.TestCase):
    FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

    def setUp(self):
        self.spec = {
            "openapi": "3.0.0",
            "info": {"title": "Demo <API> & friends"},
            "servers": [{"url": "https://example.test/api"}],
            "paths": {
                "/items/{item_id}": {
                    "get": {
                        "operationId": "getItem",
                        "parameters": [
                            {"name": "item_id", "in": "path", "required": True,
                             "schema": {"type": "integer", "example": 42}},
                            {"name": "filter", "in": "query", "schema": {"type": "string"}},
                            {"name": "X-Test", "in": "header", "schema": {"type": "string", "example": "a&b"}},
                        ],
                    },
                    "post": {
                        "summary": "Create item",
                        "requestBody": {"content": {"application/json": {
                            "schema": {"type": "object", "properties": {
                                "label": {"type": "string", "example": "<hello>"}
                            }}
                        }}},
                    },
                }
            },
        }

    def test_openapi_generation_and_xml_escaping(self):
        endpoints = core.endpoints_from_openapi(self.spec)
        self.assertEqual(["GET", "POST"], [ep["method"] for ep in endpoints])
        get_item = endpoints[0]
        self.assertEqual({"item_id": "42"}, get_item["path_vars"])
        self.assertEqual([("filter", "string")], get_item["query"])

        xml = core.build_soapui_project(self.spec["info"]["title"], endpoints,
                                        "https://example.test/api?x=1&y=2")
        root = ET.fromstring(xml)
        self.assertTrue(root.attrib["name"].startswith("Demo"))
        self.assertIn("&amp;", xml)
        self.assertIn("&lt;hello&gt;", xml)

        q = lambda tag: f"{{{CON}}}{tag}"
        interface = root.find(q("interface"))
        self.assertEqual("https://example.test/api?x=1&y=2", interface.findtext(f"{q('endpoints')}/{q('endpoint')}"))
        resources = {resource.attrib["path"]: resource for resource in interface.findall(q("resource"))}
        self.assertIn("/items/{item_id}", resources)
        resource = resources["/items/{item_id}"]
        path_params = {p.findtext(q("name")): p.findtext(q("style"))
                       for p in resource.findall(f"{q('parameters')}/{q('parameter')}")}
        self.assertEqual({"item_id": "TEMPLATE"}, path_params)
        methods = {method.attrib["method"]: method for method in resource.findall(q("method"))}
        self.assertEqual({"GET", "POST"}, set(methods))
        get_query = {p.findtext(q("name")): p.findtext(q("style"))
                     for p in methods["GET"].findall(f"{q('parameters')}/{q('parameter')}")}
        self.assertEqual({"filter": "QUERY"}, get_query)
        post_request = methods["POST"].find(q("request"))
        self.assertEqual("https://example.test/api?x=1&y=2", post_request.findtext(q("endpoint")))
        self.assertIn("<hello>", post_request.findtext(q("request")))
        properties = {prop.findtext(q("name")): prop.findtext(q("value"))
                      for prop in root.findall(f"{q('properties')}/{q('property')}")}
        self.assertEqual("https://example.test/api?x=1&y=2", properties["base_url"])
        self.assertEqual("", properties["token"])

    def test_spec_text_requires_top_level_object(self):
        with self.assertRaises(ValueError):
            core.load_spec_text("[]", "openapi.json")

    def test_json_spec_and_references_and_bearer_auth(self):
        spec = {
            "openapi": "3.0.0",
            "info": {"title": "Reference API"},
            "servers": [{"url": "https://ref.example.test"}],
            "paths": {"/users": {"post": {
                "requestBody": {"$ref": "#/components/requestBodies/CreateUser"},
                "responses": {"200": {"description": "ok"}},
            }}},
            "components": {
                "requestBodies": {"CreateUser": {"content": {"application/json": {
                    "schema": {"$ref": "#/components/schemas/User"}
                }}}},
                "schemas": {"User": {"type": "object", "properties": {
                    "name": {"type": "string", "example": "Ada"}
                }}},
                "securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer"}},
            },
            "security": [{"bearerAuth": []}],
        }
        loaded = core.load_spec_text(json.dumps(spec), "api.json")
        ep = core.endpoints_from_openapi(loaded)[0]
        self.assertEqual({"name": "Ada"}, ep["body"])
        self.assertEqual("json", ep["body_mode"])
        self.assertEqual("bearer", core.auth_from_openapi(loaded)["type"])

    def test_openapi_v2_api_key_auth_and_base_path(self):
        spec = {
            "swagger": "2.0",
            "info": {"title": "Legacy API", "version": "1.0"},
            "host": "legacy.example.test",
            "basePath": "/api/v2",
            "schemes": ["https"],
            "securityDefinitions": {
                "clientKey": {"type": "apiKey", "name": "X-Client-Key", "in": "header"}
            },
            "security": [{"clientKey": []}],
            "paths": {"/widgets": {"get": {"parameters": [
                {"name": "limit", "in": "query", "type": "integer", "default": 20},
                {"name": "X-Tenant", "in": "header", "type": "string", "default": "demo"},
            ]}}},
        }
        self.assertEqual("https://legacy.example.test/api/v2", core.base_url_from_openapi(spec))
        auth = core.auth_from_openapi(spec)
        self.assertEqual("apikey", auth["type"])
        self.assertEqual("X-Client-Key", next(v["value"] for v in auth["apikey"] if v["key"] == "key"))
        eps = core.endpoints_from_openapi(spec)
        self.assertEqual([("limit", "20")], eps[0]["query"])
        self.assertEqual([("X-Tenant", "demo")], eps[0]["headers"])

    def test_yaml_spec_parsing(self):
        yaml_text = """openapi: 3.0.0
info:
  title: YAML API
paths:
  /health:
    get:
      summary: Health
"""
        parsed = core.load_spec_text(yaml_text, "openapi.yaml")
        self.assertEqual("YAML API", parsed["info"]["title"])
        self.assertEqual("/health", core.endpoints_from_openapi(parsed)[0]["path"])

    def test_invalid_openapi_shape_and_unknown_source_fail_clearly(self):
        with self.assertRaises(ValueError):
            core.endpoints_from_openapi({"info": {"title": "No paths"}, "paths": []})
        with self.assertRaises(FileNotFoundError):
            core.collect("Z:\\certainly-not-an-api-docs-project", prefer="scan")

    def test_output_files_are_valid_utf8_and_atomic_writer_replaces(self):
        data = {"eps": core.endpoints_from_openapi(self.spec), "auth": None,
                "base_url": "https://example.test/api", "kind": "openapi"}
        with tempfile.TemporaryDirectory() as tmp:
            paths = core.write_postman(data, "Demo API", Path(tmp))
            soapui_path = core.write_soapui(data, "Demo API", Path(tmp))
            collection = json.loads(Path(paths[0]).read_text(encoding="utf-8"))
            environment = json.loads(Path(paths[1]).read_text(encoding="utf-8"))
            self.assertEqual(core.SCHEMA_URL, collection["info"]["schema"])
            self.assertEqual("https://example.test/api", next(
                v["value"] for v in environment["values"] if v["key"] == "base_url"))
            ET.parse(soapui_path)
            self.assertFalse(list(Path(tmp).glob("*.tmp")))

    def test_atomic_writer_cleans_temporary_file_when_replace_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "output.json"
            with patch.object(core.os, "replace", side_effect=OSError("simulated replace failure")):
                with self.assertRaisesRegex(OSError, "simulated replace failure"):
                    core._write_text_atomic(target, '{"ok": true}')
            self.assertFalse(target.exists())
            self.assertEqual([], list(Path(tmp).glob("*.tmp")))

    def test_unicode_and_json_special_values_round_trip(self):
        endpoint = {
            "method": "POST", "path": "/café/{id}", "query": [("q", 'a&"b')],
            "headers": [("X-Ünicode", "値<&")], "path_vars": {"id": "é"},
            "body": {"message": "こんにちは <&> \\"}, "body_mode": "json",
            "name": "Créate café", "desc": "Unicode ✓", "folder": "Données",
        }
        item = core.build_item(endpoint)
        self.assertIn("café", item["request"]["url"]["raw"])
        self.assertEqual("こんにちは <&> \\" , json.loads(item["request"]["body"]["raw"])["message"])
        xml = core.build_soapui_project("Projet café", [endpoint], "https://例.example/api")
        parsed = ET.fromstring(xml)
        self.assertEqual("Projet café", parsed.attrib["name"])
        soap_request = next(request for request in parsed.findall(f".//{{{CON}}}request")
                            if request.text and request.text.strip().startswith("{"))
        self.assertEqual("こんにちは <&> \\", json.loads(soap_request.text)["message"])

    def test_generated_postman_uses_token_environment_and_adds_response_tests(self):
        endpoint = {
            "method": "POST", "path": "/widgets", "query": [], "headers": [],
            "path_vars": {}, "body": {}, "body_mode": "json", "name": "Create widget",
            "desc": "", "folder": "Widgets",
        }
        data = {"eps": [endpoint], "auth": None, "base_url": "http://localhost:8000", "kind": "codegraph"}
        with tempfile.TemporaryDirectory() as tmp:
            collection_path, environment_path = core.write_postman(data, "Test API", Path(tmp))
            collection = json.loads(Path(collection_path).read_text(encoding="utf-8"))
            environment = json.loads(Path(environment_path).read_text(encoding="utf-8"))

        self.assertEqual("bearer", collection["auth"]["type"])
        self.assertEqual("{{token}}", collection["auth"]["bearer"][0]["value"])
        item = next(i for folder in collection["item"] for i in folder["item"]
                    if i["request"]["method"] == "POST")
        self.assertEqual("{{base_url}}/widgets", item["request"]["url"]["raw"])
        self.assertIn("Replace this object", item["request"]["body"]["description"])
        self.assertEqual("test", item["event"][0]["listen"])
        script = "\n".join(item["event"][0]["script"]["exec"])
        self.assertIn("pm.response.code", script)
        self.assertIn('pm.environment.set("token", String(responseBody.data.token));', script)
        self.assertIn("responseBody.data && responseBody.data.token", script)
        self.assertEqual(["base_url", "token"], [v["key"] for v in environment["values"]])
        self.assertEqual("", environment["values"][1]["value"])

    def test_php_inline_validation_rules_become_safe_sample_body(self):
        from api_docs_mcp.codegraph_source import _php_inline_validation_example

        source = """
        public function store(Request $request) {
            $data = $request->validate([
                'branch_id' => 'required|integer|exists:branches,id',
                'email' => 'nullable|email',
                'quantity' => ['required', 'integer', 'min:1'],
                'active' => 'boolean',
                'notes' => 'nullable|string',
                'lines.*.item_id' => 'required|integer',
            ]);
        }
        """
        self.assertEqual({"branch_id": 0, "email": "user@example.com", "quantity": 0,
                          "active": True, "notes": "string"},
                         _php_inline_validation_example(source))

    def test_openapi_without_security_does_not_invent_token_auth(self):
        data = {"eps": core.endpoints_from_openapi(self.spec), "auth": None,
                "base_url": "https://example.test/api", "kind": "openapi"}
        collection = core.build_collection("OpenAPI", data["eps"], data["auth"])
        self.assertNotIn("auth", collection)

    def test_empty_filename_slug_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Name must contain"):
                core.write_soapui({"eps": [], "base_url": "", "auth": None}, "///", Path(tmp))

    def test_file_walker_skips_zip_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "api.py").write_text("", encoding="utf-8")
            (root / "ignored.zip").write_bytes(b"not inspected")
            self.assertEqual(["api.py"], [p.name for p in core.iter_files(root, ".py", ".zip")])

    def test_persistent_json_yaml_and_framework_fixtures(self):
        json_data = core.load_spec_text((self.FIXTURES / "openapi.json").read_text(encoding="utf-8"),
                                        "openapi.json")
        yaml_data = core.load_spec_text((self.FIXTURES / "openapi.yaml").read_text(encoding="utf-8"),
                                        "openapi.yaml")
        self.assertEqual("Fixture API", json_data["info"]["title"])
        self.assertEqual("YAML Fixture API", yaml_data["info"]["title"])

        python_eps = core.scan_python(self.FIXTURES)
        node_eps = core.scan_node(self.FIXTURES)
        self.assertIn(("GET", "/v1/health/{service_id}"),
                      [(ep["method"], ep["path"]) for ep in python_eps])
        self.assertIn(("GET", "/health"), [(ep["method"], ep["path"]) for ep in node_eps])

    def test_empty_project_returns_empty_scan_with_note(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("api_docs_mcp.codegraph_source.endpoints_from_codegraph", return_value=[]):
            result = core.collect(tmp, prefer="scan")
        self.assertEqual([], result["eps"])
        self.assertEqual("scan", result["kind"])
        self.assertTrue(result["notes"])

    def test_invalid_codegraph_database_falls_back_to_openapi_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".codegraph").mkdir()
            (root / ".codegraph" / "codegraph.db").write_bytes(b"not a sqlite database")
            (root / "openapi.json").write_bytes((self.FIXTURES / "openapi.json").read_bytes())
            result = core.collect(str(root), prefer="auto")
        self.assertEqual("openapi", result["kind"])
        self.assertEqual("GET", result["eps"][0]["method"])
        self.assertTrue(any("CodeGraph" in note or "index" in note.lower() for note in result["notes"]))

    def test_auto_index_is_never_run_unless_explicitly_enabled(self):
        from api_docs_mcp import codegraph_source

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(codegraph_source.shutil, "which", return_value="codegraph") as which, \
                patch.object(codegraph_source.subprocess, "run") as run:
            notes = []
            self.assertEqual([], codegraph_source.endpoints_from_codegraph(Path(tmp), notes, auto_index=False))
        which.assert_called_once_with("codegraph")
        run.assert_not_called()
        self.assertTrue(any("auto_index=true" in note for note in notes))

    def test_auto_index_timeout_returns_clear_fallback_note(self):
        from api_docs_mcp import codegraph_source

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(codegraph_source.shutil, "which", return_value="codegraph"), \
                patch.object(codegraph_source.subprocess, "run", side_effect=subprocess.TimeoutExpired("codegraph", 600)) as run:
            notes = []
            result = codegraph_source.endpoints_from_codegraph(Path(tmp), notes, auto_index=True)
        self.assertEqual([], result)
        run.assert_called_once()
        self.assertEqual(600, run.call_args.kwargs["timeout"])
        self.assertTrue(any("timed out" in note for note in notes))

    def test_codegraph_subprocesses_use_utf8_replacement_decoding(self):
        from api_docs_mcp import codegraph_source

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".codegraph").mkdir()
            (root / ".codegraph" / "codegraph.db").write_bytes(b"invalid")
            with patch.object(codegraph_source.shutil, "which", return_value="codegraph"), \
                    patch.object(codegraph_source.subprocess, "run", return_value=type(
                        "Completed", (), {"returncode": 0, "stderr": "", "stdout": ""})()) as run:
                codegraph_source.endpoints_from_codegraph(root, [], auto_index=False, sync=True)
        self.assertEqual("utf-8", run.call_args.kwargs["encoding"])
        self.assertEqual("replace", run.call_args.kwargs["errors"])

    def test_auto_index_nonzero_exit_returns_diagnostic_note(self):
        from api_docs_mcp import codegraph_source

        failed = type("Completed", (), {"returncode": 2, "stderr": "no framework detected", "stdout": ""})()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(codegraph_source.shutil, "which", return_value="codegraph"), \
                patch.object(codegraph_source.subprocess, "run", return_value=failed):
            notes = []
            result = codegraph_source.endpoints_from_codegraph(Path(tmp), notes, auto_index=True)
        self.assertEqual([], result)
        self.assertTrue(any("no framework detected" in note for note in notes))

    def test_auto_index_success_must_create_index(self):
        from api_docs_mcp import codegraph_source

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / ".codegraph" / "codegraph.db"

            def run(*args, **kwargs):
                db.parent.mkdir(parents=True)
                db.touch()
                return type("Completed", (), {"returncode": 0, "stderr": "", "stdout": ""})()

            with patch.object(codegraph_source.shutil, "which", return_value="codegraph"), \
                    patch.object(codegraph_source.subprocess, "run", side_effect=run), \
                    patch.object(codegraph_source, "_Graph", side_effect=OSError("test graph unavailable")):
                notes = []
                result = codegraph_source.endpoints_from_codegraph(root, notes, auto_index=True)
        self.assertEqual([], result)
        self.assertTrue(any("Built CodeGraph index" in note for note in notes))

    def test_static_scanners_keep_duplicate_route_declarations_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text('@app.get("/health")\ndef a(): pass\n', encoding="utf-8")
            (root / "b.py").write_text('@app.get("/health")\ndef b(): pass\n', encoding="utf-8")
            eps = core.scan_python(root)
        self.assertEqual(2, len([ep for ep in eps if ep["method"] == "GET" and ep["path"] == "/health"]))

    def test_fetch_spec_url_rejects_non_http_scheme(self):
        with self.assertRaisesRegex(ValueError, "HTTP or HTTPS"):
            core.fetch_spec_url("file:///private/spec.json")

    def test_fetch_spec_url_rejects_oversized_content(self):
        class FakeResponse:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://example.test/spec.json"

            def read(self, limit):
                return b"x" * limit

        with patch.object(core.urllib.request, "urlopen", return_value=FakeResponse()):
            with self.assertRaisesRegex(ValueError, "size limit"):
                core.fetch_spec_url("https://example.test/spec.json")


if __name__ == "__main__":
    unittest.main()