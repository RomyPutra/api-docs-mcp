"""End-to-end stdio MCP test; skipped when the MCP SDK is not installed."""
import asyncio
import os
import sys
import unittest
from pathlib import Path

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = StdioServerParameters = stdio_client = None


@unittest.skipIf(ClientSession is None, "MCP SDK client is not installed")
class MCPStdioIntegrationTests(unittest.TestCase):
    def test_initialize_discover_and_call_scan_tool(self):
        root = Path(__file__).resolve().parents[1]
        fixture = root / "fixtures" / "openapi.json"

        async def exercise():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "api_docs_mcp", "serve"],
                env={**os.environ, "PYTHONPATH": str(root / "src")},
            )
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    names = {tool.name for tool in listed.tools}
                    self.assertTrue({"scan_api_project", "generate_postman",
                                     "generate_soapui", "generate_all"} <= names)
                    result = await session.call_tool("scan_api_project", {
                        "source": str(fixture), "prefer": "openapi"
                    })
                    self.assertFalse(result.isError)
                    self.assertTrue(result.content)

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()