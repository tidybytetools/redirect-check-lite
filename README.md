<p>
  <a href="https://github.com/tidybytetools">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/tidybytetools/redirect-check-lite/main/assets/tidybytetools-lockup-dark.png">
      <img alt="Tidy Byte Tools" src="https://raw.githubusercontent.com/tidybytetools/redirect-check-lite/main/assets/tidybytetools-lockup-light.png" height="44">
    </picture>
  </a>
</p>

# redirect-check-lite

<!-- tbt-top-cta -->
[![Run it hosted, no install](https://img.shields.io/badge/Run%20it%20hosted-no%20install-0b7285?style=for-the-badge)](https://apify.com/tidybytetools/redirect-map-checker?ref=readme_top_button)

**One-line install:** `pipx install redirect-check-lite` (or `pip install redirect-check-lite`). Hosted runs are pay per use on Apify. Apify's free plan includes monthly credit, enough to try it.

**Install in Claude Code:** `claude mcp add redirect-check-lite -- uvx --from "redirect-check-lite[mcp]" redirect-check-lite-mcp`  
**Use it when you ask:** "Check my redirect map after the site move."

[![Tests](https://github.com/tidybytetools/redirect-check-lite/actions/workflows/tests.yml/badge.svg)](https://github.com/tidybytetools/redirect-check-lite/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://github.com/tidybytetools/redirect-check-lite/blob/main/LICENSE)

Free tool that tests a site-move redirect map. Give it old URL, new URL pairs. It visits every old URL, follows the redirects, and tells you pass, warn or fail for each one, with a fix in plain words.

Need more than 200 pairs, or want to run it from an API or n8n? See the pay-per-use version: **[Redirect Map Checker](https://tidybytetools.com/tools/redirect-map-checker/?utm_source=github&utm_medium=readme&utm_campaign=redirect-check-lite)**.

Runs on your own computer. MIT license. Python 3.10 or newer, on Windows, Mac and Linux.

Also searched as: site migration redirect checker, 301 redirect test, redirect map validator, check redirect chain, bulk redirect checker, redirect loop finder

## Example

Your map (`map.csv`):

```
old,new
/old-a,/new-a
/old-c,/new-c
/gone,/new-a
```

Run:

```
redirect-check-lite map.csv --base https://old.example.com
```

You get:

```
PASS  line 2: https://old.example.com/old-a  [301 > 200]  ok
WARN  line 3: https://old.example.com/old-c  [301 > 301 > 200]  chain
      Fix: Point the old URL straight at the final page so there is only one redirect.
FAIL  line 4: https://old.example.com/gone  [404]  not-redirected
      Fix: The old URL is gone and nothing sends visitors to the new page. Add a redirect rule.

3 checked: 1 pass, 1 warn, 1 fail. Not ready yet.
```

The exit code is 0 when nothing failed and 2 when something failed, so you can use it in a build check.

<!-- mcp-name: io.github.tidybytetools/redirect-check-lite -->
<!-- mcp-name: com.tidybytetools/redirect-check-lite -->

## Install

```
pip install redirect-check-lite
```

The basic install is small. The MCP server for your AI app is optional and needs the `mcp` extra, which pulls in a bigger package:

```
pip install "redirect-check-lite[mcp]"
```

Not on PyPI yet? Install from GitHub: `pip install git+https://github.com/tidybytetools/redirect-check-lite`

## Use it

```
redirect-check-lite map.csv --base https://old.example.com   # map has paths like /old-page
redirect-check-lite map.csv                                  # map has full web addresses
redirect-check-lite map.csv --csv results.csv                # also save a CSV
redirect-check-lite map.csv --expect any                     # 301, 302 and 307 are all fine
redirect-check-lite map.csv --max-chain 2                    # allow 2 redirects in a row
redirect-check-lite map.csv --fail-on warn                   # exit 2 on warnings too
cat map.csv | redirect-check-lite - --json                   # one JSON object, for scripts and AI agents
```

Your map can use commas, tabs, semicolons, pipes, or an arrow like `old -> new`. A header row is fine.

Python:

```python
from redirect_check_lite import check_pairs
r = check_pairs("https://old.com/a,https://new.com/a")
r["summary"]["readyToLaunch"], r["rows"][0]["verdict"]
```

## What the verdicts mean

| Verdict | What it means |
|---|---|
| `ok` | One permanent redirect (301 or 308) straight to the right page, and that page loads. |
| `chain` | It gets there, but through 2 or more redirects. |
| `temporary-redirect` | It gets there, but a step is 302, 303 or 307 when you wanted a permanent one. |
| `wrong-status` | Right page, but not the redirect code you asked for. |
| `wrong-target` | It ends on a different page than your map says. |
| `no-redirect` | The old URL still loads by itself. |
| `not-redirected` | The old URL is gone (404 or 410) and nothing redirects. |
| `target-broken` | It goes to the right place, but that page is broken. |
| `loop` | The redirects go in a circle. |
| `too-many-hops` | More than 10 redirects in a row. |
| `error` | No answer (site not found, timeout, bad certificate). |
| `busy` | The site kept answering 429 or 503 (rate limited), so the pair could not be judged. It is a warning, not a failure: run it again later. The tool waits as long as the site's `Retry-After` asks (up to 8 seconds) before trying again. |

It also warns about the map itself: the same old URL listed twice with different targets, old equal to new, and targets that are also old URLs.

## For AI agents (MCP)

Start the MCP server with `uvx --from "redirect-check-lite[mcp]" redirect-check-lite-mcp`. Two tools:
- `check_redirects`: a whole map (a file path or text) in, one row per pair out.
- `check_one_redirect`: one old URL and the page it should end on.

Both only send web requests to the URLs you give them. They change nothing on your computer.

Example config for Claude Desktop or Cursor:

```json
{"mcpServers": {"redirect-check-lite": {"command": "uvx", "args": ["--from", "redirect-check-lite[mcp]", "redirect-check-lite-mcp"]}}}
```

## What the free tier does and does not do

| | Free (this tool) | Pay per use ([Apify](https://tidybytetools.com/tools/redirect-map-checker/?utm_source=github&utm_medium=readme&utm_campaign=redirect-check-lite)) |
|---|---|---|
| Pairs per run | first 200 | up to 100,000 |
| Same verdicts and fixes | yes | yes |
| Checks the map itself | yes | yes |
| Speed limit per site | fixed at 5 a second | you choose |
| Saves only the pairs with a problem | no | yes |
| Run from an API, n8n, Make or a schedule | no | yes |
| Map from a link or a spreadsheet export | no | yes |

## FAQ

**Why is my 302 a warning?** A 302 means "temporary". Search engines may keep the old URL. Use a 301 or 308 for pages that moved for good.

**What if the server refuses HEAD requests?** It asks again with GET before judging.

**Does it follow redirects to other sites?** Yes, up to 10 in a row, so you can test moves to a new domain.

**Will it overload my server?** No. It sends at most 5 requests a second to one site, and 4 at a time. Only test sites you own or may test.

**Does it send my map anywhere?** No. It only talks to the URLs in your map.

## Links

- Website: [tidybytetools.com/tools/redirect-map-checker](https://tidybytetools.com/tools/redirect-map-checker/?utm_source=github&utm_medium=readme&utm_campaign=redirect-check-lite)
- Source and issues: [github.com/tidybytetools/redirect-check-lite](https://github.com/tidybytetools/redirect-check-lite)
- More free tools: [github.com/tidybytetools](https://github.com/tidybytetools)
