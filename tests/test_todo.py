import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
STATUS = shutil.which("todo-status")
CONTENT = """# Checklist
Categories: infra

## 1. Active work

- [ ] **Normal work** (p2) [feature] (added 2019-12-01)
  Keep the full continuation in previews.
- [x] **Done milestone** (p1) [test] (added 2019-12-01) (done 2019-12-20 10:00) (due 2020-01-01)
  Completed details are still available with --all.
- [ ] **Urgent work** (p1) [bug] (added 2019-12-01) (due 2020-01-01)
  A real overdue task.

```markdown
## Not a real section
- [ ] **Phantom task** (p1) [bug]
```

## 2. Completed archive

- [X] **Archived work** (p3) [infra] (added 2019-12-01) (done 2019-12-20 10:00)
"""


@unittest.skipUnless(STATUS, "The global todo-status is an optional integration")
class TodoViewerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="harmonic todo ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.file = self.root / "TODO with spaces.md"
        self.file.write_text(CONTENT)
        self.environment = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "1",
                            "TODO_TODAY": "2026-10-22", "FZF_DEFAULT_OPTS_FILE": "/dev/null",
                            "FZF_DEFAULT_OPTS": ""}

    def run_tool(self, script, *arguments, environment=None):
        return subprocess.run([str(script), "-f", str(self.file), *arguments],
                              env=environment or self.environment, cwd=ROOT,
                              text=True, capture_output=True, timeout=10)

    def test_default_and_all_views_keep_task_states_and_counts(self):
        for options in ((), ("--pretty",)):
            default = self.run_tool(STATUS, *options)
            self.assertEqual(default.returncode, 0, default.stderr)
            self.assertIn("☐", default.stdout)
            self.assertNotIn("Done milestone", default.stdout)
            self.assertNotIn("Completed archive", default.stdout)
            self.assertNotIn("Phantom task", default.stdout)
            self.assertNotIn("\033[", default.stdout)
            complete = self.run_tool(STATUS, "--all", *options)
            self.assertEqual(complete.returncode, 0, complete.stderr)
            self.assertIn("☑", complete.stdout)
            self.assertIn("Done milestone", complete.stdout)
            self.assertIn("Archived work", complete.stdout)
            self.assertIn("2 open", complete.stdout)
            self.assertIn("P1 1", complete.stdout)
            self.assertIn("1 overdue", complete.stdout)
        selected = self.run_tool(STATUS, "--all", "1")
        self.assertIn("Completed details", selected.stdout)
        self.assertIn("Keep the full continuation", selected.stdout)
        self.assertNotIn("Archived work", selected.stdout)
        default_section = self.run_tool(STATUS, "1")
        self.assertNotIn("Done milestone", default_section.stdout)
        self.assertNotIn("Completed details", default_section.stdout)

    def test_tsv_and_metadata_audit_preserve_line_ranges_and_ignore_examples(self):
        listing = self.run_tool(STATUS, "--all", "-l")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        rows = [line.split("\t") for line in listing.stdout.splitlines()]
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(len(row) == 10 for row in rows))
        self.assertEqual([row[8:] for row in rows], [["0", "☐"], ["1", "☑"], ["0", "☐"], ["1", "☑"]])
        for row in rows:
            first, last = map(int, row[:2])
            self.assertIn(row[3], CONTENT.splitlines()[first - 1])
            self.assertGreaterEqual(last, first)
        audited = self.run_tool(STATUS, "--all", "--check")
        self.assertEqual(audited.returncode, 0, audited.stdout + audited.stderr)
        self.file.write_text(CONTENT + "\n- [ ] Needs metadata\n")
        bad = self.run_tool(STATUS, "--check")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("missing priority, category", bad.stdout)

    def test_help_version_and_invalid_options_need_no_todo_file(self):
        self.file.unlink()
        for flag in ("-h", "--help"):
            result = self.run_tool(STATUS, flag)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--all", result.stdout)
            self.assertIn("open items", result.stdout)
            self.assertIn("Examples:", result.stdout)
        version = self.run_tool(STATUS, "-v")
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertRegex(version.stdout, r"^todo-status \d+\.\d+\.\d+\n$")
        bad = self.run_tool(STATUS, "--unknown")
        self.assertEqual(bad.returncode, 2)
        missing = subprocess.run([STATUS, "-f"], env=self.environment,
                                 text=True, capture_output=True, timeout=10)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("requires", missing.stderr)


if __name__ == "__main__":
    unittest.main()
