import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redirect_check_lite as rc
from helpers import Site, ROUTES


class Core(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = Site(ROUTES)

    @classmethod
    def tearDownClass(cls):
        cls.site.close()

    def run_map(self, lines, **kw):
        text = "\n".join(l.replace("{b}", self.site.url) for l in lines)
        res = rc.check_pairs(text, **kw)
        return {r["oldUrl"].replace(self.site.url, ""): r for r in res["rows"]}, res

    def test_each_verdict(self):
        rows, res = self.run_map([
            "{b}/old-a,{b}/new-a", "{b}/old-b,{b}/new-b", "{b}/old-c,{b}/new-c", "{b}/old-d,{b}/new-d",
            "{b}/new-a,{b}/new-b", "{b}/gone,{b}/new-a", "{b}/loop1,{b}/new-a", "{b}/old-e,{b}/broken"])
        v = {k: r["verdict"] for k, r in rows.items()}
        self.assertEqual(v["/old-a"], "ok")
        self.assertEqual(v["/old-b"], "temporary-redirect")
        self.assertEqual(v["/old-c"], "chain")
        self.assertEqual(v["/old-d"], "wrong-target")
        self.assertEqual(v["/new-a"], "no-redirect")
        self.assertEqual(v["/gone"], "not-redirected")
        self.assertEqual(v["/loop1"], "loop")
        self.assertEqual(v["/old-e"], "target-broken")
        s = res["summary"]
        self.assertEqual(s["checked"], 8)
        self.assertEqual(s["pass"], 1)
        self.assertFalse(s["readyToLaunch"])
        self.assertEqual(rows["/old-c"]["statusChain"], "301 > 301 > 200")

    def test_ready_to_launch(self):
        _rows, res = self.run_map(["{b}/old-a,{b}/new-a"])
        self.assertTrue(res["summary"]["readyToLaunch"])

    def test_paths_with_base_and_expect_any(self):
        rows, _ = self.run_map(["/old-b,/new-b"], base=self.site.url, expect="any")
        self.assertEqual(rows["/old-b"]["verdict"], "ok")

    def test_max_chain(self):
        rows, _ = self.run_map(["{b}/old-c,{b}/new-c"], max_chain=2)
        self.assertEqual(rows["/old-c"]["verdict"], "ok")

    def test_duplicates_and_bad_rows_are_skipped(self):
        _rows, res = self.run_map(["{b}/old-a,{b}/new-a", "{b}/old-a,{b}/new-a", "/relative,/other"])
        self.assertEqual(res["summary"]["checked"], 1)
        self.assertEqual(len(res["skipped"]), 2)

    def test_free_limit(self):
        lines = [f"{self.site.url}/old-a?n={i},{self.site.url}/new-a?n={i}" for i in range(7)]
        res = rc.check_pairs("\n".join(lines), limit=5)
        self.assertEqual(res["summary"]["checked"], 5)
        self.assertTrue(res["truncated"])
        self.assertEqual(rc.MAX_PAIRS, 200)

    def test_empty_map_is_a_plain_error(self):
        with self.assertRaises(ValueError) as cm:
            rc.check_pairs("   \n")
        self.assertIn("No redirect pairs", str(cm.exception))

    def test_csv(self):
        _rows, res = self.run_map(["{b}/old-d,{b}/new-d"])
        out = rc.rows_to_csv(res["rows"]).splitlines()
        self.assertTrue(out[0].startswith("line,oldUrl,expectedUrl,verdict"))
        self.assertIn("wrong-target", out[1])

    def test_header_row_and_arrows(self):
        rows, _ = self.run_map(["old,new", "{b}/old-a -> {b}/new-a"])
        self.assertEqual(rows["/old-a"]["verdict"], "ok")


if __name__ == "__main__":
    unittest.main()
