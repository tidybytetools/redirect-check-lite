import email.utils, os, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redirect_check_lite as rc
from helpers import Site, ROUTES


class RetryAfter(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(rc.retry_after_secs("3"), 3.0)
        self.assertEqual(rc.retry_after_secs(" 0 "), 0.0)

    def test_capped(self):
        self.assertEqual(rc.retry_after_secs("3600"), rc.RETRY_AFTER_CAP)

    def test_http_date(self):
        now = time.time()
        v = email.utils.formatdate(now + 5, usegmt=True)
        self.assertAlmostEqual(rc.retry_after_secs(v, now=now), 5.0, delta=1.0)

    def test_date_in_past_is_zero(self):
        self.assertEqual(rc.retry_after_secs("Fri, 31 Dec 1999 23:59:59 GMT"), 0.0)

    def test_garbage_and_missing(self):
        for v in (None, "", "soon", "-5", "1.5e9", "Mon, 99 Foo"):
            self.assertIsNone(rc.retry_after_secs(v), v)


class Backoff(unittest.TestCase):
    def test_full_jitter_bounds(self):
        self.assertEqual(rc.backoff_delay(3, base=1.0, cap=4.0, rand=lambda: 1.0), 4.0)  # capped
        self.assertEqual(rc.backoff_delay(0, base=1.0, cap=4.0, rand=lambda: 0.5), 0.5)
        self.assertEqual(rc.backoff_delay(5, rand=lambda: 0.0), 0.0)

    def test_fetch_hop_waits_retry_after_then_gives_up(self):
        site = Site({"/x": (429, {"Retry-After": "2"})})
        waits = []
        try:
            status, _, _ = rc.fetch_hop(site.url + "/x", retries=2, sleep=waits.append)
        finally:
            site.close()
        self.assertEqual(status, 429)
        self.assertEqual(waits, [2.0, 2.0])


class BusyVerdict(unittest.TestCase):
    def test_busy_is_a_warning_not_a_failure(self):
        site = Site(ROUTES)
        try:
            text = f"{site.url}/busy-old,{site.url}/new-a\n{site.url}/old-f,{site.url}/busy-new\n"
            res = rc.check_pairs(text)
        finally:
            site.close()
        rows = {r["oldUrl"].replace(site.url, ""): r for r in res["rows"]}
        self.assertEqual(rows["/busy-old"]["verdict"], "busy")
        self.assertEqual(rows["/old-f"]["verdict"], "busy")
        self.assertEqual(rows["/old-f"]["severity"], "warn")
        self.assertEqual(res["summary"]["fail"], 0)
        self.assertFalse(res["summary"]["readyToLaunch"])
        self.assertTrue(rows["/busy-old"]["advice"])


if __name__ == "__main__":
    unittest.main()
