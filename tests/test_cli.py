import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout, redirect_stderr
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import redirect_check_lite as rc
from helpers import Site, ROUTES


def cli(*args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    old_in = sys.stdin
    if stdin is not None:
        sys.stdin = io.StringIO(stdin)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = rc.main(list(args))
    finally:
        sys.stdin = old_in
    return code, out.getvalue(), err.getvalue()


class Cli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = Site(ROUTES)
        cls.d = tempfile.mkdtemp()
        cls.good = os.path.join(cls.d, "good.csv")
        cls.bad = os.path.join(cls.d, "bad.csv")
        open(cls.good, "w").write(f"old,new\n/old-a,/new-a\n")
        open(cls.bad, "w").write(f"old,new\n/old-a,/new-a\n/old-d,/new-d\n/old-b,/new-b\n")

    @classmethod
    def tearDownClass(cls):
        cls.site.close()

    def test_good_map_exits_0(self):
        code, out, _ = cli(self.good, "--base", self.site.url)
        self.assertEqual(code, 0)
        self.assertIn("Ready to launch", out)

    def test_bad_map_exits_2_and_says_fix(self):
        code, out, _ = cli(self.bad, "--base", self.site.url)
        self.assertEqual(code, 2)
        self.assertIn("FAIL", out)
        self.assertIn("WARN", out)
        self.assertIn("Fix:", out)

    def test_fail_on_never_and_warn(self):
        self.assertEqual(cli(self.bad, "--base", self.site.url, "--fail-on", "never")[0], 0)
        warn_only = os.path.join(self.d, "warn.csv")
        open(warn_only, "w").write("/old-b,/new-b\n")
        self.assertEqual(cli(warn_only, "--base", self.site.url)[0], 0)
        self.assertEqual(cli(warn_only, "--base", self.site.url, "--fail-on", "warn")[0], 2)

    def test_json_output_and_csv_file(self):
        out_csv = os.path.join(self.d, "out.csv")
        code, out, _ = cli(self.bad, "--base", self.site.url, "--json", "--csv", out_csv)
        data = json.loads(out)
        self.assertEqual(data["summary"]["checked"], 3)
        self.assertEqual(data["summary"]["fail"], 1)
        self.assertTrue(open(out_csv).read().startswith("line,oldUrl"))

    def test_stdin(self):
        code, out, _ = cli("-", "--base", self.site.url, "--json", stdin="/old-a -> /new-a\n")
        self.assertEqual(json.loads(out)["summary"]["pass"], 1)

    def test_errors_are_plain(self):
        code, _, err = cli(os.path.join(self.d, "nope.csv"))
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("error:"))
        code, _, err = cli("-", stdin="")
        self.assertEqual(code, 1)
        self.assertIn("No redirect pairs", err)

    def test_version_and_help_as_real_process(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "redirect_check_lite.py"), "--version"], capture_output=True, text=True)
        self.assertIn("redirect-check-lite " + rc.__version__, r.stdout)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "redirect_check_lite.py"), "--help"], capture_output=True, text=True)
        self.assertIn("tidybytetools.com/tools/redirect-map-checker", r.stdout)


if __name__ == "__main__":
    unittest.main()
