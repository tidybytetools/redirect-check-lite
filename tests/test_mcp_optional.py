"""mcp is an optional extra: the basic install must work without it and say what to install."""
import os, subprocess, sys, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MODULE = "redirect_check_lite"
DIST = "redirect-check-lite"
CMD = "redirect-check-lite-mcp"


def read_pyproject():
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        return f.read()


class McpIsOptional(unittest.TestCase):
    def run_py(self, code):
        env = dict(os.environ, PYTHONPATH=ROOT)
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)

    def test_core_import_does_not_load_mcp(self):
        p = self.run_py("import sys; sys.modules['mcp'] = None; import %s" % MODULE)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_server_command_without_the_extra_is_friendly(self):
        p = self.run_py("import sys; sys.modules['mcp'] = None; import %s as m; sys.exit(m.mcp_main())" % MODULE)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(DIST + "[mcp]", p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_mcp_subcommand_without_the_extra_is_friendly(self):
        p = self.run_py("import sys; sys.modules['mcp'] = None; import %s as m; sys.exit(m.run_mcp())" % MODULE)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(DIST + "[mcp]", p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_pyproject_has_mcp_only_as_an_extra(self):
        text = read_pyproject()
        deps = text.split("dependencies = [", 1)[1].split("\n]", 1)[0]
        self.assertNotIn("mcp", deps)
        self.assertIn("[project.optional-dependencies]", text)
        extra = text.split("[project.optional-dependencies]", 1)[1].split("\n[", 1)[0]
        self.assertIn("mcp>=1.10", extra)

    def test_console_script_goes_through_the_friendly_entry_point(self):
        self.assertIn('%s = "%s:mcp_main"' % (CMD, MODULE), read_pyproject())


if __name__ == "__main__":
    unittest.main()
