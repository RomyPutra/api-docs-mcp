"""Exercise the installed package with its required MCP client over stdio."""
import asyncio
import json
import tempfile
import xml.etree.ElementTree as ET
import sys
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPStdioIntegrationTests(unittest.TestCase):
    def test_initialize_discover_and_call_scan_tool(self):
        root = Path(__file__).resolve().parents[1]
        fixture = root / "fixtures" / "openapi.json"

        async def exercise():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-m", "api_docs_mcp", "serve"],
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
                    with tempfile.TemporaryDirectory() as tmp:
                        for name, count in [('generate_postman', 2), ('generate_soapui', 1), ('generate_all', 3)]:
                            args = {'source': str(fixture), 'out_dir': tmp}
                            if name != 'generate_soapui':
                                args['env_vars'] = {'region': 'local'}
                            reply = await session.call_tool(name, args)
                            self.assertFalse(reply.isError, reply.content)
                            data = json.loads(reply.content[0].text)
                            self.assertEqual(('openapi', 1, count), (data['source_kind'], data['endpoints'], len(data['files'])))
                            for filename in data['files']:
                                path = Path(filename)
                                self.assertEqual(Path(tmp).resolve(), path.parent.resolve())
                                if path.suffix == '.xml':
                                    self.assertEqual('rest', ET.parse(path).find('.//{*}interface').get('type'))
                                else:
                                    artifact = json.loads(path.read_text(encoding='utf-8'))
                                    if 'values' in artifact:
                                        self.assertIn(('region', 'local'), [(v['key'], v['value']) for v in artifact['values']])
                                    else:
                                        req = artifact['item'][0]['item'][0]['request']
                                        self.assertEqual(('GET', '{{base_url}}/health'), (req['method'], req['url']['raw']))
                            reply = await session.call_tool(name, dict(args, source=str(Path(tmp) / 'missing.json')))
                            self.assertTrue(reply.isError)
                            self.assertIn('Not found', reply.content[0].text)

        asyncio.run(asyncio.wait_for(exercise(), timeout=45))


if __name__ == "__main__":
    unittest.main()