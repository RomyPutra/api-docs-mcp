import sqlite3
import tempfile
import unittest
from pathlib import Path

from api_docs_mcp import core, codegraph_source as cg


class DiscoveryContract(unittest.TestCase):
    def test_scan_skips_dependencies_and_interpolated_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'vendor').mkdir()
            (root / 'vendor' / 'example.js').write_text("router.get('/dependency', cb)")
            (root / 'app.js').write_text("router.get(`/users/${value}`, cb); router.get('/health', cb)")
            result = core.collect(tmp, prefer='scan')
            self.assertEqual(['/health'], [ep['path'] for ep in result['eps']])
            self.assertIn('NOT resolved', ' '.join(result['notes']))

    def test_index_schema_and_duplicate_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / '.codegraph' / 'codegraph.db'
            index.parent.mkdir()
            con = sqlite3.connect(index)
            try:
                con.executescript("""
                    create table nodes(id integer, name text, kind text, qualified_name text,
                        file_path text, start_line integer, end_line integer, language text);
                    create table edges(source integer, target integer, kind text);
                    insert into nodes(id,name,kind,file_path,start_line) values
                        (1,'GET /health','route','api.php',1), (2,'GET /health','route','api.php',2);
                """)
                eps = cg.endpoints_from_codegraph(root, [], sync=False)
                self.assertEqual([('GET', '/health')], [(ep['method'], ep['path']) for ep in eps])
                con.execute('drop table edges')
                notes = []
                self.assertEqual([], cg.endpoints_from_codegraph(root, notes, sync=False))
                self.assertIn('unsupported CodeGraph schema', notes[0])
            finally:
                con.close()

    def test_normalized_endpoint(self):
        base = dict(method='get', path='/ok', folder='demo', name='ok')
        self.assertEqual('GET', core.normalize_endpoint(base)['method'])
        for bad in [dict(method=''), dict(path='relative'), dict(headers='oops'), dict(body={}, body_mode=None)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                core.normalize_endpoint(dict(base, **bad))