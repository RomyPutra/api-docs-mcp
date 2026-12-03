import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from api_docs_mcp import cli, installer


class CliTests(unittest.TestCase):
    def test_version_and_help(self):
        with self.assertRaises(SystemExit) as version:
            cli.main(["--version"])
        self.assertEqual(0, version.exception.code)
        with self.assertRaises(SystemExit) as help_result:
            cli.main(["--help"])
        self.assertEqual(0, help_result.exception.code)

    def test_generate_writes_all_assets_from_openapi_fixture(self):
        spec = {
            "openapi": "3.0.0",
            "info": {"title": "CLI Test"},
            "servers": [{"url": "https://api.example.test"}],
            "paths": {"/health": {"get": {"summary": "Health"}}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_file = root / "openapi.json"
            spec_file.write_text(json.dumps(spec), encoding="utf-8")
            out = root / "generated"
            args = Namespace(path=str(spec_file), base_url=None, prefer="openapi", auto_index=False,
                             name=None, out=str(out), format="all")
            cli.cmd_generate(args)
            self.assertTrue((out / "cli_test.postman_collection.json").is_file())
            self.assertTrue((out / "cli_test.postman_environment.json").is_file())
            self.assertTrue((out / "cli_test-soapui-project.xml").is_file())


class InstallerTests(unittest.TestCase):
    def test_install_and_uninstall_preserve_unrelated_mcp_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "mcp.json"
            config.write_text(json.dumps({"other": {"enabled": True},
                                          "mcpServers": {"existing": {"command": "keep"}}}),
                             encoding="utf-8")
            target = ("Test Agent", lambda: config, lambda: config, lambda: True, installer._plain)
            with patch.dict(installer.TARGETS, {"test-agent": target}), \
                    patch.object(installer, "server_command", return_value=("api-docs", ["serve"])):
                self.assertIn("ok", installer.install(["test-agent"])[0])
                installed = json.loads(config.read_text(encoding="utf-8"))
                self.assertEqual({"enabled": True}, installed["other"])
                self.assertIn("existing", installed["mcpServers"])
                self.assertIn("api-docs", installed["mcpServers"])
                self.assertTrue(config.with_name("mcp.json.api-docs.bak").exists())
                self.assertIn("removed", installer.uninstall(["test-agent"])[0])
                final = json.loads(config.read_text(encoding="utf-8"))
                self.assertEqual({"command": "keep"}, final["mcpServers"]["existing"])
                self.assertNotIn("api-docs", final["mcpServers"])

    def test_invalid_json_reports_failure_without_overwriting_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "mcp.json"
            original = "{invalid"
            config.write_text(original, encoding="utf-8")
            target = ("Test Agent", lambda: config, lambda: config, lambda: True, installer._plain)
            with patch.dict(installer.TARGETS, {"test-agent": target}), \
                    patch.object(installer, "server_command", return_value=("api-docs", ["serve"])):
                result = installer.install(["test-agent"])
            self.assertIn("FAIL", result[0])
            self.assertEqual(original, config.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()