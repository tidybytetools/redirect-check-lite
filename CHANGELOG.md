# Changelog

What changed in redirect-check-lite, newest first.

## 0.1.1 - 2026-12-03

- A site that keeps answering 429 or 503 now gets a new `busy` verdict (a warning) instead of `not-redirected` or `target-broken`. Busy is not broken.
- Waits as long as the site's `Retry-After` header asks (seconds or an HTTP date, capped at 8 seconds) before trying again; otherwise backs off with random jitter so parallel checks do not retry in lockstep.

## 0.1.0 - 2026-12-02

- First release.
- Checks each old URL by following its redirects by hand, up to 10 hops, and gives a verdict: ok, chain, temporary-redirect, wrong-status, wrong-target, no-redirect, not-redirected, target-broken, loop, too-many-hops or error.
- Free tier checks the first 200 pairs, 4 at a time, at most 5 requests a second to one site.
- Options: `--base`, `--new-base`, `--expect`, `--max-chain`, `--ignore-query`, `--csv`, `--json` and `--fail-on`. Exit code 2 when problems are found.
- Free MCP server with two tools: `check_redirects` and `check_one_redirect`. Start it with `uvx redirect-check-lite mcp`.
- Needs Python 3.10 or newer.
