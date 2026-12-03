"""Free MCP server for redirect-check-lite (stdio).

Run:  uvx redirect-check-lite mcp
  or: uvx --from redirect-check-lite redirect-check-lite-mcp
"""
import os
from typing import Annotated, Literal
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
import redirect_check_lite as lite

mcp = FastMCP("redirect-check-lite")

# These tools send web requests (HEAD, then GET if HEAD is refused) to the URLs you give them, and change nothing on your computer.
NET = dict(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)

Expect = Annotated[Literal["permanent", "any", "301", "302", "307", "308"], Field(description="Redirect type you expect. permanent means 301 or 308 (the default).")]


@mcp.tool(title="Check a redirect map", annotations=ToolAnnotations(title="Check a redirect map", **NET))
def check_redirects(
        path: Annotated[str, Field(description="Full path to a local file of old,new pairs (CSV, tab, semicolon, pipe, or 'old -> new' lines). Leave empty if you pass text.")] = "",
        text: Annotated[str, Field(description="The redirect map as text, one pair per line, like: https://old.com/a,https://new.com/a. Leave empty if you pass path.")] = "",
        base: Annotated[str, Field(description="Site address added to old paths like /old-page, e.g. https://old.example.com. Only needed when the map has paths.")] = "",
        new_base: Annotated[str, Field(description="Site address added to new paths. Default: same as base.")] = "",
        expect: Expect = "permanent",
        max_chain: Annotated[int, Field(description="Most redirects in a row before a chain warning. Default 1.", ge=1, le=10)] = 1,
        ignore_query: Annotated[bool, Field(description="Ignore ?query=parts when comparing the final page.")] = False) -> dict:
    """Test a site-move redirect map: follow each old URL by hand and say whether it ends on the right new page.

    Use this before or after a site move, a domain change or a URL cleanup. For each pair it returns a
    verdict (ok, chain, temporary-redirect, wrong-status, wrong-target, no-redirect, not-redirected,
    target-broken, loop, too-many-hops, error, busy), the real status chain (like 301 > 200), the final URL,
    and a plain fix. Does not change anything; it only sends HEAD or GET requests to the URLs you give it.
    Only test sites you own or may test.

    Free limits: the first 200 pairs, 4 at a time, at most 5 requests a second to one site.
    Returns {"summary": {"checked","pass","warn","fail","readyToLaunch",...}, "rows": [...], "truncated", "skipped"}.
    """
    if bool(path) == bool(text):
        raise ValueError("give exactly one of path or text")
    body = lite.read_text(os.path.expanduser(path)) if path else text
    return lite.check_pairs(body, base, new_base, expect, max_chain, ignore_query=ignore_query)


@mcp.tool(title="Check one redirect", annotations=ToolAnnotations(title="Check one redirect", **NET))
def check_one_redirect(
        old_url: Annotated[str, Field(description="The old URL, full address with https://.")],
        new_url: Annotated[str, Field(description="The page it should end on, full address with https://.")],
        expect: Expect = "permanent") -> dict:
    """Check one redirect: does old_url end on new_url, with the right redirect type and no chain?

    Same checks as check_redirects, for a single pair. Returns one row: verdict, severity (pass, warn or fail),
    statusChain, finalUrl, notes and a plain fix. Only sends HEAD or GET requests to old_url and what it redirects to.
    """
    res = lite.check_pairs(f"{old_url},{new_url}", expect=expect)
    return res["rows"][0]


def main():
    mcp.run()


if __name__ == "__main__":
    main()
