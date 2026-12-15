#!/usr/bin/env python3
"""redirect-check-lite (MIT): test a site-move redirect map.

Give pairs: old URL -> the page it should land on. For each pair the tool follows the
redirect chain by hand and says what really happens (ok, chain, temporary-redirect,
wrong-target, no-redirect, not-redirected, target-broken, loop, too-many-hops, error).

Standard library only (the MCP server needs the mcp package). Free tier: 200 pairs per run.
It only sends HEAD or GET requests to the URLs you give it. Check sites you own or may test.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import re
import socket
import ssl
import random
import time
import urllib.parse
import http.client
import email.utils

__version__ = "0.2.0"
PRO_URL = "https://tidybytetools.com/tools/redirect-map-checker/"
MAX_PAIRS = 200
UA = "Mozilla/5.0 (compatible; TidyByteTools-RedirectCheckLite/0.1; +https://tidybytetools.com/tools/redirect-map-checker/)"
PERMANENT = {301, 308}
TEMPORARY = {302, 303, 307}
REDIRECT = PERMANENT | TEMPORARY
PASS, WARN, FAIL = "pass", "warn", "fail"
SEVERITY = {"ok": PASS, "chain": WARN, "temporary-redirect": WARN, "wrong-target": FAIL, "no-redirect": FAIL,
            "not-redirected": FAIL, "target-broken": FAIL, "loop": FAIL, "too-many-hops": FAIL, "error": FAIL,
            "wrong-status": WARN, "busy": WARN}
ADVICE = {
    "ok": "",
    "chain": "Point the old URL straight at the final page so there is only one redirect.",
    "temporary-redirect": "Use a 301 (or 308) for a page that moved for good. A 302 tells search engines the move is temporary.",
    "wrong-target": "The redirect ends on a different page than your map says. Fix the rule or fix the map.",
    "no-redirect": "The old URL still shows a page. Add a redirect rule for it.",
    "not-redirected": "The old URL is gone and nothing sends visitors to the new page. Add a redirect rule.",
    "target-broken": "The redirect works but the new page is broken. Fix the new page.",
    "loop": "The redirects go in a circle. Find the two rules that point at each other.",
    "too-many-hops": "Too many redirects in a row. Point the old URL straight at the final page.",
    "error": "We could not get an answer from this URL. Check the address and try again.",
    "wrong-status": "The redirect works, but its status code is not the one you asked for.",
    "busy": "The site said it is busy (429 or 503), so this pair could not be judged. Run the check again later.",
}
BUSY = {429, 503}
RETRY_AFTER_CAP = 8.0  # never wait longer than this for one Retry-After


# ---------------------------------------------------------------- URL helpers
def quote_url(url):
    """Make a URL safe to send: IDNA host, percent-encode spaces and non-ASCII, keep existing %XX."""
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    try:
        host_ascii = host.encode("idna").decode("ascii")
    except UnicodeError:
        host_ascii = host
    netloc = host_ascii
    if ":" in host_ascii:
        netloc = f"[{host_ascii}]"
    if u.port:
        netloc += f":{u.port}"
    if u.username:
        netloc = urllib.parse.quote(u.username) + (":" + urllib.parse.quote(u.password or "") if u.password else "") + "@" + netloc
    safe = "/%:@!$&'()*+,;=~-._"
    return urllib.parse.urlunsplit((u.scheme, netloc, urllib.parse.quote(u.path, safe=safe),
                                    urllib.parse.quote(u.query, safe=safe + "?"), ""))


def normalize(url, ignore_trailing_slash=True, ignore_www=True, ignore_scheme=False, ignore_query=False,
              ignore_case=False):
    """A comparable form of a URL (fragment dropped, host lower-cased, default port dropped)."""
    try:
        u = urllib.parse.urlsplit(str(url).strip())
    except ValueError:
        return str(url).strip()
    scheme = u.scheme.lower()
    host = (u.hostname or "").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    if ignore_www and host.startswith("www."):
        host = host[4:]
    port = u.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    path = urllib.parse.unquote(u.path) or "/"
    if ignore_trailing_slash and len(path) > 1:
        path = path.rstrip("/") or "/"
    if ignore_case:
        path = path.lower()
    query = "" if ignore_query else "&".join(sorted(p for p in u.query.split("&") if p))
    if ignore_scheme:
        scheme = ""
    return f"{scheme}://{host}{':' + str(port) if port else ''}{urllib.parse.quote(path, safe='/%:@!$&()*+,;=~-._')}{'?' + query if query else ''}"


def add_scheme(u):
    u = str(u or "").strip()
    if u and "://" not in u and not u.startswith("/") and re.match(r"^[\w.-]+\.[A-Za-z]{2,}(/|$|\?|:)", u):
        return "https://" + u
    return u


def resolve(u, base):
    """Turn /path into https://site/path using base when needed. Returns "" if it cannot be a web link."""
    u = add_scheme(u)
    if not u:
        return ""
    if u.startswith("/") or not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", u):
        if not base:
            return ""
        u = urllib.parse.urljoin(base if base.endswith("/") else base + "/", u.lstrip("/") if not u.startswith("//") else u)
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    return u


# ---------------------------------------------------------------- reading the map
OLD_NAMES = ("old", "oldurl", "old_url", "source", "sourceurl", "source_url", "from", "legacy", "legacyurl", "origin", "url", "redirectfrom")
NEW_NAMES = ("new", "newurl", "new_url", "target", "targeturl", "target_url", "to", "destination", "dest", "redirectto", "newlocation")
STATUS_NAMES = ("status", "code", "statuscode", "type", "redirecttype", "expectedstatus")


def _clean(s):
    return re.sub(r"[^a-z_]", "", str(s).lower())


def parse_mapping(text):
    """Text -> list of dicts {line, old, new, expected}. Accepts CSV/TSV/semicolon/pipe with or without a header,
    and lines like 'old -> new' or 'old => new'. '#' starts a comment line. Never raises."""
    t = (text or "").lstrip("\ufeff")
    lines = [ln for ln in t.splitlines()]
    rows = []
    arrow = re.compile(r"\s*(?:->|=>|→|-->)\s*")
    body = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if arrow.search(s):
            parts = [p.strip() for p in arrow.split(s, maxsplit=1)]
            body.append((i, parts))
    if body:
        for i, parts in body:
            rows.append({"line": i, "old": parts[0], "new": parts[1].split()[0] if parts[1].split() else "", "expected": None})
        return rows
    sample = "\n".join(ln for ln in lines if ln.strip() and not ln.strip().startswith("#"))[:4096]
    if not sample:
        return []
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    recs = []
    for i, ln in enumerate(lines, 1):
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        try:
            cells = next(csv.reader(io.StringIO(ln), dialect))
        except (csv.Error, StopIteration):
            continue
        recs.append((i, [c.strip() for c in cells]))
    if not recs:
        return []
    head = [_clean(c) for c in recs[0][1]]
    old_i = next((k for k, c in enumerate(head) if c in OLD_NAMES), None)
    new_i = next((k for k, c in enumerate(head) if c in NEW_NAMES), None)
    st_i = next((k for k, c in enumerate(head) if c in STATUS_NAMES), None)
    words_only = all(re.fullmatch(r"[A-Za-z _-]*", c) for c in recs[0][1])  # a URL or path is never a header
    has_header = words_only and old_i is not None and new_i is not None and old_i != new_i
    data = recs[1:] if has_header else recs
    if not has_header:
        old_i, new_i, st_i = 0, 1, 2
    for i, cells in data:
        old = cells[old_i] if old_i < len(cells) else ""
        new = cells[new_i] if new_i < len(cells) else ""
        exp = None
        if st_i is not None and st_i < len(cells) and re.fullmatch(r"30[1-8]", cells[st_i].strip()):
            exp = int(cells[st_i].strip())
        if len(cells) == 1 and not has_header:
            new = ""
        rows.append({"line": i, "old": old, "new": new, "expected": exp})
    return rows


def map_problems(rows, norm):
    """Problems visible in the map itself, before any request: same old URL twice with different targets,
    old == new, or a target that is itself an old URL (a chain by design). Returns {line: [messages]}."""
    out = {}
    first = {}
    olds = {}
    for r in rows:
        if r.get("_old") and r.get("_new"):
            olds.setdefault(norm(r["_old"]), []).append(r)
    for r in rows:
        msgs = []
        o, n = r.get("_old"), r.get("_new")
        if o and n:
            if norm(o) == norm(n):
                msgs.append("The old URL and the new URL are the same.")
            same = olds.get(norm(o), [])
            if len(same) > 1:
                targets = {norm(x["_new"]) for x in same}
                if len(targets) > 1:
                    msgs.append("This old URL appears more than once with different targets (lines " + ", ".join(str(x["line"]) for x in same) + ").")
                elif same[0] is not r:
                    msgs.append(f"Duplicate of line {same[0]['line']}.")
            nxt = olds.get(norm(n))
            if nxt and norm(n) != norm(o):
                msgs.append(f"The new URL is also an old URL in the map (line {nxt[0]['line']}), so this will chain.")
        if msgs:
            out[r["line"]] = msgs
    return out


# ---------------------------------------------------------------- following redirects by hand
class Hop(dict):
    pass


def _once(url, method, timeout, ua, ctx):
    u = urllib.parse.urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    host = u.hostname
    t0 = time.time()
    if u.scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        target = (u.path or "/") + ("?" + u.query if u.query else "")
        conn.request(method, target, headers={"User-Agent": ua, "Accept": "*/*", "Accept-Encoding": "identity",
                                              "Connection": "close"})
        resp = conn.getresponse()
        status = resp.status
        loc = resp.getheader("Location")
        return status, loc, int((time.time() - t0) * 1000), retry_after_secs(resp.getheader("Retry-After"))
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def retry_after_secs(value, cap=RETRY_AFTER_CAP, now=None):
    """Seconds to wait from a Retry-After value (delay-seconds or HTTP-date, RFC 9110 10.2.3), capped. None if absent or bad."""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    if v.isdigit():
        secs = float(v)
    else:
        try:
            when = email.utils.parsedate_to_datetime(v)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        secs = when.timestamp() - (time.time() if now is None else now)
    return max(0.0, min(secs, cap))


def backoff_delay(attempt, base=0.5, cap=4.0, rand=random.random):
    """Capped exponential backoff with full jitter: a random wait between 0 and min(cap, base * 2**attempt)."""
    return rand() * min(cap, base * (2 ** attempt))


def plain_network_error(e):
    if isinstance(e, ssl.SSLCertVerificationError):
        return "The site's security certificate is not valid (" + (getattr(e, "verify_message", "") or "certificate error") + ")."
    if isinstance(e, ssl.SSLError):
        return "Secure connection (HTTPS) failed."
    if isinstance(e, socket.gaierror):
        return "Could not find this site (DNS lookup failed)."
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "The site did not answer in time."
    if isinstance(e, ConnectionRefusedError):
        return "The site refused the connection."
    if isinstance(e, ConnectionResetError):
        return "The connection was reset."
    if isinstance(e, http.client.HTTPException):
        return "The site sent a reply we could not read."
    if isinstance(e, ValueError):
        return "This does not look like a valid web address."
    return (str(e) or e.__class__.__name__)[:160]


def fetch_hop(url, timeout=20, ua=UA, ctx=None, retries=2, sleep=time.sleep, blocked=None):
    """One request, no redirect following. HEAD first; GET if HEAD fails or is refused. Returns (status, location, ms).
    Raises on network trouble after retries."""
    if blocked and blocked(urllib.parse.urlsplit(url).hostname):
        raise ValueError("blocked address")
    ctx = ctx or ssl.create_default_context()
    last = None
    for attempt in range(retries + 1):
        try:
            status, loc, ms, wait = _once(url, "HEAD", timeout, ua, ctx)
            if status in (400, 403, 404, 405, 406, 429, 500, 501, 502, 503) and not (loc and status in REDIRECT):
                try:  # some servers answer HEAD differently from GET: ask again with GET before judging
                    status2, loc2, ms2, wait2 = _once(url, "GET", timeout, ua, ctx)
                    status, loc, ms, wait = status2, loc2, ms + ms2, wait2
                except Exception:  # noqa: BLE001
                    pass
            if status in BUSY and attempt < retries:
                # Busy is not broken: wait as long as the site asks (capped), else back off with jitter.
                sleep(wait if wait is not None else backoff_delay(attempt, base=1.0))
                continue
            return status, loc, ms
        except (socket.timeout, TimeoutError, ConnectionResetError, ConnectionAbortedError, http.client.RemoteDisconnected) as e:
            last = e
            if attempt < retries:
                sleep(backoff_delay(attempt, base=0.3, cap=2.0))
                continue
            raise
        except ssl.SSLCertVerificationError:
            raise
        except OSError as e:
            last = e
            raise
    raise last  # pragma: no cover


def trace(url, max_hops=10, fetch=fetch_hop, **kw):
    """Follow redirects from url. Returns dict: hops [{url,status,location,ms}], final_url, final_status, loop, too_many, error."""
    hops, seen = [], set()
    cur = url
    out = {"hops": hops, "final_url": url, "final_status": None, "loop": False, "too_many": False, "error": None, "ms": 0}
    for _ in range(max_hops + 1):
        key = cur
        if key in seen:
            out["loop"] = True
            return out
        seen.add(key)
        try:
            status, loc, ms = fetch(quote_url(cur), **kw)
        except Exception as e:  # noqa: BLE001
            out["error"] = plain_network_error(e)
            out["final_url"] = cur
            return out
        out["ms"] += ms
        hops.append({"url": cur, "status": status, "location": loc if status in REDIRECT or loc else None, "ms": ms})
        out["final_url"], out["final_status"] = cur, status
        if status in REDIRECT and loc:
            nxt = urllib.parse.urljoin(cur, loc.strip())
            p = urllib.parse.urlsplit(nxt)
            if p.scheme not in ("http", "https") or not p.hostname:
                out["error"] = "The redirect points to something that is not a web address: " + loc[:120]
                return out
            cur = urllib.parse.urldefrag(nxt)[0]
            continue
        return out
    out["too_many"] = True
    return out


# ---------------------------------------------------------------- judging one row
class Rules:
    def __init__(self, expect="permanent", max_hops=10, ignore_trailing_slash=True, ignore_www=True,
                 ignore_scheme=False, ignore_query=False, ignore_case=False, max_chain=1):
        self.expect = expect  # permanent | any | 301 | 302 | 307 | 308 ...
        self.max_hops = max(1, min(int(max_hops), 20))
        self.ignore_trailing_slash = ignore_trailing_slash
        self.ignore_www = ignore_www
        self.ignore_scheme = ignore_scheme
        self.ignore_query = ignore_query
        self.ignore_case = ignore_case
        self.max_chain = max(1, int(max_chain))

    def norm(self, u):
        return normalize(u, self.ignore_trailing_slash, self.ignore_www, self.ignore_scheme, self.ignore_query, self.ignore_case)


def judge(old, new, tr, rules, row_expected=None):
    """-> (verdict, notes list)."""
    notes = []
    hops = tr["hops"]
    redirects = [h for h in hops if h["status"] in REDIRECT and h.get("location")]
    if tr["error"] and not hops:
        return "error", [tr["error"]]
    if tr["loop"]:
        return "loop", ["Redirect loop: " + " -> ".join(h["url"] for h in hops[:6]) + " -> ..."]
    if tr["too_many"]:
        return "too-many-hops", [f"More than {rules.max_hops} redirects in a row."]
    if tr["error"]:
        # an error after at least one hop: the redirect chain broke
        notes.append(tr["error"])
        return ("error" if not redirects else "target-broken"), notes
    final_status = tr["final_status"]
    final_url = tr["final_url"]
    if final_status in BUSY and (not redirects or rules.norm(final_url) == rules.norm(new)):
        # Still rate-limited after retries: say so instead of calling a working redirect broken.
        where = "old URL" if not redirects else "new page"
        return "busy", [f"The {where} answered {final_status} (busy) every time we asked."]
    if not redirects:
        if final_status is not None and 200 <= final_status < 300:
            return "no-redirect", [f"The old URL answers {final_status} and does not redirect."]
        return "not-redirected", [f"The old URL answers {final_status} and does not redirect."]
    matches = rules.norm(final_url) == rules.norm(new)
    if not matches:
        notes.append(f"Ends on {final_url} (status {final_status}).")
        if final_status is not None and final_status >= 400:
            notes.append("That page is also broken.")
        return "wrong-target", notes
    if final_status is None or final_status >= 400 or final_status < 200:
        return "target-broken", [f"The new page answers {final_status}."]
    want = row_expected or rules.expect
    first = redirects[0]["status"]
    bad_code = False
    if want == "permanent":
        bad_code = any(h["status"] not in PERMANENT for h in redirects)
    elif str(want).isdigit():
        bad_code = redirects[0]["status"] != int(want)
    if bad_code:
        codes = ", ".join(str(h["status"]) for h in redirects)
        notes.append(f"Redirect status {codes}; expected {'301 or 308' if want == 'permanent' else want}.")
        return "temporary-redirect" if want == "permanent" else "wrong-status", notes
    if len(redirects) > rules.max_chain:
        notes.append(f"{len(redirects)} redirects in a row: " + " -> ".join([redirects[0]["url"]] + [h.get("location") or "" for h in redirects]))
        return "chain", notes
    return "ok", notes


def check_row(old, new, rules, row_expected=None, **kw):
    tr = trace(old, rules.max_hops, **kw)
    verdict, notes = judge(old, new, tr, rules, row_expected)
    return tr, verdict, notes


# ---------------------------------------------------------------- the free tier
PRO_LINE = f"Tip: need more than {MAX_PAIRS} pairs, or API and webhook runs? Pay-per-use version:\n  {PRO_URL}"
MAX_BYTES = 10_000_000
WORKERS = 4
MIN_GAP = 0.2  # seconds between requests to the same site (5 a second)


class _Gate:
    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.next = {}

    def wait(self, host):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next.get(host, 0))
            self.next[host] = t + MIN_GAP
        if t > now:
            time.sleep(t - now)


def check_pairs(text, base="", new_base="", expect="permanent", max_chain=1, max_hops=10, timeout=20,
                ignore_query=False, ignore_trailing_slash=True, ignore_www=True, ignore_scheme=False, ignore_case=False,
                limit=MAX_PAIRS):
    """Map text -> dict {summary, rows, truncated, skipped}. Raises ValueError with a plain message."""
    rules = Rules(expect=expect, max_hops=max_hops, max_chain=max_chain, ignore_query=ignore_query,
                  ignore_trailing_slash=ignore_trailing_slash, ignore_www=ignore_www, ignore_scheme=ignore_scheme,
                  ignore_case=ignore_case)
    base = add_scheme(base.strip()) if base else ""
    new_base = add_scheme(new_base.strip()) if new_base else base
    raw = parse_mapping(text)
    if not raw:
        raise ValueError("No redirect pairs found. Use lines like: old-url,new-url (or old-url -> new-url).")
    skipped, rows_in, seen = [], [], set()
    for i, r in enumerate(raw, 1):
        r["line"] = r.get("line") or i
        r["_old"], r["_new"] = resolve(r["old"], base), resolve(r["new"], new_base)
        if not r["_old"] or not r["_new"]:
            skipped.append({"line": r["line"], "old": r["old"], "new": r["new"], "why": "not a full web address (use --base for paths like /old-page)"})
            continue
        key = (rules.norm(r["_old"]), rules.norm(r["_new"]))
        if key in seen:
            skipped.append({"line": r["line"], "old": r["old"], "new": r["new"], "why": "duplicate pair"})
            continue
        seen.add(key)
        rows_in.append(r)
    if not rows_in:
        raise ValueError("No valid pairs to check. " + (skipped[0]["why"] if skipped else ""))
    truncated = len(rows_in) > limit
    rows_in = rows_in[:limit]
    problems = map_problems(rows_in, rules.norm)
    gate, cache, lock = _Gate(), {}, __import__("threading").Lock()

    def work(r):
        old = r["_old"]
        with lock:
            tr = cache.get(rules.norm(old))
        if tr is None:
            def fetch(url, **kw):
                gate.wait(urllib.parse.urlsplit(url).hostname or "")
                return fetch_hop(url, timeout=timeout)
            tr = trace(old, rules.max_hops, fetch=fetch)
            with lock:
                cache[rules.norm(old)] = tr
        verdict, notes = judge(old, r["_new"], tr, rules, r.get("expected"))
        redirects = [h for h in tr["hops"] if h["status"] in REDIRECT and h.get("location")]
        return {"line": r["line"], "oldUrl": old, "expectedUrl": r["_new"], "verdict": verdict, "severity": SEVERITY[verdict],
                "finalUrl": tr["final_url"], "finalStatus": tr["final_status"], "redirectCount": len(redirects),
                "statusChain": " > ".join(str(h["status"]) for h in tr["hops"]), "hops": tr["hops"],
                "notes": notes + problems.get(r["line"], []), "advice": ADVICE[verdict]}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(work, rows_in))
    by = {}
    for r in rows:
        by[r["verdict"]] = by.get(r["verdict"], 0) + 1
    fails = sum(1 for r in rows if r["severity"] == FAIL)
    warns = sum(1 for r in rows if r["severity"] == WARN)
    summary = {"checked": len(rows), "pass": len(rows) - fails - warns, "warn": warns, "fail": fails, "byVerdict": by,
               "readyToLaunch": fails == 0 and warns == 0, "mapProblems": len(problems)}
    return {"summary": summary, "rows": rows, "truncated": truncated, "skipped": skipped}


def read_text(path, max_bytes=MAX_BYTES):
    if os.path.getsize(path) > max_bytes:
        raise ValueError(f"{path} is bigger than {max_bytes // 1_000_000} MB")
    data = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    return data.decode("cp1252", "replace")


def rows_to_csv(rows):
    cols = ["line", "oldUrl", "expectedUrl", "verdict", "severity", "finalUrl", "finalStatus", "redirectCount", "statusChain", "notes", "advice"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([" | ".join(r[c]) if isinstance(r.get(c), list) else ("" if r.get(c) is None else r.get(c)) for c in cols])
    return buf.getvalue()


MCP_HELP = 'The MCP server needs the optional "mcp" package. Install it with:  pip install "redirect-check-lite[mcp]"'


def run_mcp():
    try:
        import redirect_check_lite_mcp
    except ImportError as e:
        print(f"error: {MCP_HELP}\n({e})", file=sys.stderr)
        return 1
    redirect_check_lite_mcp.main()
    return 0


def mcp_main():
    """Entry point for the redirect-check-lite-mcp command: a friendly message if the mcp extra is missing."""
    return run_mcp()


def _print_table(res):
    mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}
    for r in res["rows"]:
        print(f"{mark[r['severity']]}  line {r['line']}: {r['oldUrl']}  [{r['statusChain'] or 'no answer'}]  {r['verdict']}")
        if r["severity"] != "pass":
            for n in r["notes"][:3]:
                print(f"      {n}")
            print(f"      Fix: {r['advice']}")
    s = res["summary"]
    print(f"\n{s['checked']} checked: {s['pass']} pass, {s['warn']} warn, {s['fail']} fail. " +
          ("Ready to launch." if s["readyToLaunch"] else "Not ready yet."))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["mcp"]:
        return run_mcp()
    p = argparse.ArgumentParser(
        prog="redirect-check-lite",
        description="Test a site-move redirect map: for each old URL, do the redirects end on the right new page? "
                    "\nRun `redirect-check-lite mcp` to start the MCP server (to read a file named mcp, use ./mcp).\n",
        epilog=PRO_LINE, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("map", help="file with old,new pairs (CSV, tab, semicolon, pipe or 'old -> new' lines), or - for stdin")
    p.add_argument("--base", default="", help="site address added to old paths like /old-page, e.g. https://old.example.com")
    p.add_argument("--new-base", default="", help="site address added to new paths (default: same as --base)")
    p.add_argument("--expect", default="permanent", choices=["permanent", "any", "301", "302", "307", "308"], help="redirect type you expect (default permanent = 301 or 308)")
    p.add_argument("--max-chain", type=int, default=1, help="most redirects allowed before a chain warning (default 1)")
    p.add_argument("--ignore-query", action="store_true", help="ignore ?query=parts when comparing the final page")
    p.add_argument("--timeout", type=int, default=20, help="seconds to wait for each page (default 20)")
    p.add_argument("--csv", help="also save the results as a CSV file")
    p.add_argument("--json", action="store_true", help="print one JSON object for scripts and AI agents")
    p.add_argument("--fail-on", choices=["fail", "warn", "never"], default="fail", help="exit with code 2 when a pair has this severity or worse (default fail)")
    p.add_argument("-q", "--quiet", action="store_true", help="no tip line")
    p.add_argument("--version", action="version", version=f"redirect-check-lite {__version__}")
    a = p.parse_args(argv)
    try:
        text = sys.stdin.read() if a.map == "-" else read_text(a.map)
        res = check_pairs(text, a.base, a.new_base, a.expect, a.max_chain, timeout=max(3, min(a.timeout, 60)), ignore_query=a.ignore_query)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if a.csv:
        with open(a.csv, "w", encoding="utf-8", newline="") as f:
            f.write(rows_to_csv(res["rows"]))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_table(res)
        if res["truncated"]:
            print(f"note: only the first {MAX_PAIRS} pairs were checked (free limit).", file=sys.stderr)
        for s in res["skipped"][:5]:
            print(f"skipped line {s['line']}: {s['why']}", file=sys.stderr)
        if not a.quiet and sys.stderr.isatty():
            print(PRO_LINE, file=sys.stderr)
    s = res["summary"]
    if a.fail_on == "fail" and s["fail"]:
        return 2
    if a.fail_on == "warn" and (s["fail"] or s["warn"]):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
