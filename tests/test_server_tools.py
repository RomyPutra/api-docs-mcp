import importlib
import sys
import types
import unittest
from unittest.mock import patch


class FakeFastMCP:
    def __init__(self, name, instructions=""):
        self.name = name
        self.instructions = instructions
        self.tools = {}

    def tool(self):
        def register(fn):
            self.tools[fn.__name__] = fn
            return fn
        return register

    def run(self):
        raise AssertionError("run is not expected in a unit test")


class ServerToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fake_mcp = types.ModuleType("mcp")
        fake_server = types.ModuleType("mcp.server")
        fake_fastmcp = types.ModuleType("mcp.server.fastmcp")
        fake_fastmcp.FastMCP = FakeFastMCP
        fake_mcp.server = fake_server
        fake_server.fastmcp = fake_fastmcp
        cls.modules_patch = patch.dict(sys.modules, {
            "mcp": fake_mcp,
            "mcp.server": fake_server,
            "mcp.server.fastmcp": fake_fastmcp,
        })
        cls.modules_patch.start()
        cls.server = importlib.import_module("api_docs_mcp.server")

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("api_docs_mcp.server", None)
        cls.modules_patch.stop()

    def test_tools_register_with_documented_purpose(self):
        self.assertEqual({"scan_api_project", "generate_postman", "generate_soapui", "generate_all"},
                         set(self.server.mcp.tools))
        self.assertIn("SOAP/WSDL", self.server.mcp.tools["generate_soapui"].__doc__)
        self.assertIn("Writes nothing", self.server.mcp.tools["scan_api_project"].__doc__)

    def test_scan_returns_endpoint_summary_without_writing(self):
        sample = {"title": "Sample", "kind": "openapi", "base_url": "https://api.test",
                  "notes": [], "eps": [{"method": "GET", "path": "/health", "folder": "system"}]}
        with patch.object(self.server.core, "collect", return_value=sample) as collect:
            result = self.server.scan_api_project("C:/api", prefer="openapi")
        collect.assert_called_once_with("C:/api", None, "openapi", False)
        self.assertEqual(1, result["count"])
        self.assertEqual(["GET /health  [system]"], result["endpoints"])


if __name__ == "__main__":
    unittest.main()