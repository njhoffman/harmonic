"""Runs the web interface's vitest suite and a production build under the project test command."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from support import requires

WEB = Path(__file__).resolve().parents[1] / "web"
READY = shutil.which("npx") and (WEB / "node_modules/.bin/vitest").exists()


@requires(READY, "Install the web packages with `just web-install`")
class FrontendTests(unittest.TestCase):
    def run_npx(self, *args):
        return subprocess.run(["npx", "--no-install", *args], cwd=WEB, capture_output=True, text=True, timeout=300,
                              env={**os.environ, "NO_COLOR": "1", "CI": "1"})

    def test_vitest_suite_passes(self):
        result = self.run_npx("vitest", "run")
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        self.assertRegex(result.stdout, r"Tests\s+\d+ passed")

    def test_production_build_includes_the_wiki(self):
        with tempfile.TemporaryDirectory() as out:
            result = self.run_npx("vite", "build", "--outDir", out, "--emptyOutDir")
            self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-2000:])
            bundle = "".join(p.read_text() for p in Path(out, "assets").glob("*.js"))
            self.assertIn("Glossary", bundle)  # docs/wiki pages are bundled at build time
            self.assertTrue((Path(out) / "index.html").is_file())


if __name__ == "__main__":
    unittest.main()
