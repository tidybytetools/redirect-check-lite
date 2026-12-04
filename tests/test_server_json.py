import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import redirect_check_lite as m  # noqa: E402


class ServerJsonTests(unittest.TestCase):
    """The MCP Registry rejects the whole publish (HTTP 422) on these."""

    def setUp(self):
        with open(os.path.join(ROOT, "server.json"), encoding="utf-8") as f:
            self.server = json.load(f)

    def test_description_fits_registry_limit(self):
        self.assertLessEqual(len(self.server["description"]), 100)
        self.assertTrue(self.server["description"].strip())

    def test_versions_match_package(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            version = re.search(r'^version = "([^"]+)"', f.read(), re.M).group(1)
        self.assertEqual(version, m.__version__)
        self.assertEqual(self.server["version"], version)
        for pkg in self.server["packages"]:
            self.assertEqual(pkg["version"], version)


if __name__ == "__main__":
    unittest.main()
