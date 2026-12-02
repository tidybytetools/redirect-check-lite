"""Starts the MCP server over stdio (both ways it can start), lists tools, and calls each one."""
import asyncio, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from helpers import Site, ROUTES

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def data(res):
    if res.structuredContent is not None:
        return res.structuredContent
    return json.loads(res.content[0].text)


def run(args, fn):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=args, cwd=ROOT)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await fn(s)
    return asyncio.run(go())


@unittest.skipIf(ClientSession is None, "mcp package not installed")
class Mcp(unittest.TestCase):
    def test_tools_and_annotations(self):
        for args in (["redirect_check_lite.py", "mcp"], ["redirect_check_lite_mcp.py"]):
            tools = run(args, lambda s: s.list_tools())
            by = {t.name: t for t in tools.tools}
            self.assertEqual(set(by), {"check_redirects", "check_one_redirect"})
            for t in by.values():
                self.assertEqual(t.annotations.readOnlyHint, True)
                self.assertEqual(t.annotations.openWorldHint, True)
                self.assertTrue(t.description and t.inputSchema.get("properties"))

    def test_check_redirects_text_and_path(self):
        site = Site(ROUTES)
        try:
            text = f"{site.url}/old-a,{site.url}/new-a\n{site.url}/old-d,{site.url}/new-d"
            r = data(run(["redirect_check_lite_mcp.py"], lambda s: s.call_tool("check_redirects", {"text": text})))
            self.assertEqual(r["summary"]["checked"], 2)
            self.assertEqual(r["summary"]["fail"], 1)
            with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
                f.write("/old-a,/new-a\n")
            r = data(run(["redirect_check_lite_mcp.py"], lambda s: s.call_tool("check_redirects", {"path": f.name, "base": site.url})))
            self.assertTrue(r["summary"]["readyToLaunch"])
            os.unlink(f.name)
        finally:
            site.close()

    def test_check_one_redirect(self):
        site = Site(ROUTES)
        try:
            r = data(run(["redirect_check_lite_mcp.py"], lambda s: s.call_tool("check_one_redirect", {"old_url": site.url + "/old-b", "new_url": site.url + "/new-b"})))
            self.assertEqual(r["verdict"], "temporary-redirect")
            self.assertEqual(r["severity"], "warn")
        finally:
            site.close()

    def test_needs_exactly_one_of_path_or_text(self):
        res = run(["redirect_check_lite_mcp.py"], lambda s: s.call_tool("check_redirects", {}))
        self.assertTrue(res.isError)


if __name__ == "__main__":
    unittest.main()
