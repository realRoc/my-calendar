"""Tests for the /pr reviewer's prompt diff budget (diff_budget.py).

realRoc/dsh-screensaver#29 changed 5.5 KB of source and ~12 MB of generated
single-file `themes/*/index.html`. review_with_opus.sh piped the whole diff to
`claude` over stdin, the CLI refused it ("piped stdin input exceeds 10MB"), and
every retry failed the same way, so the SHA was never reviewed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_SCRIPTS = ROOT / ".agents" / "skills" / "pr" / "scripts"
HELPER = SKILL_SCRIPTS / "diff_budget.py"
REVIEWER = SKILL_SCRIPTS / "review_with_opus.sh"

_spec = importlib.util.spec_from_file_location("diff_budget", HELPER)
diff_budget = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(diff_budget)

STDIN_LIMIT = 10 * 1024 * 1024


def section(path: str, added: str, *, new: bool = False) -> str:
    head = f"diff --git a/{path} b/{path}\n"
    if new:
        head += "new file mode 100644\nindex 0000000..1111111\n--- /dev/null\n"
    else:
        head += "index 1111111..2222222 100644\n" f"--- a/{path}\n"
    return head + f"+++ b/{path}\n@@ -0,0 +1 @@\n+{added}\n"


def big_theme(path: str, size: int) -> str:
    return section(path, "<html><img src='data:image/png;base64," + "A" * size + "'></html>", new=True)


class ApplyBudgetTests(unittest.TestCase):
    def budget(self, diff: str, **kwargs):
        options = {"exclude_globs": [], "omit_paths": set(), "max_file_bytes": None, "max_total_bytes": None}
        options.update(kwargs)
        trimmed, excluded, omitted = diff_budget.apply_budget(diff.encode(), **options)
        return trimmed.decode(), excluded, omitted

    def test_small_diff_is_untouched(self):
        diff = section("src/a.js", "x") + section("src/b.js", "y")
        trimmed, excluded, omitted = self.budget(diff, max_file_bytes=10_000, max_total_bytes=100_000)
        self.assertEqual(trimmed, diff)
        self.assertEqual((excluded, omitted), ([], []))

    def test_oversized_file_is_left_out_but_source_stays(self):
        diff = section("src/render.js", "setPixelRatio(1)") + big_theme("themes/aurora/index.html", 50_000)
        trimmed, excluded, omitted = self.budget(diff, max_file_bytes=10_000, max_total_bytes=40_000)
        self.assertIn("setPixelRatio(1)", trimmed)
        self.assertNotIn("themes/aurora/index.html", trimmed)
        self.assertEqual(excluded, [])
        self.assertEqual([name for _, name in omitted], ["themes/aurora/index.html"])
        self.assertGreater(omitted[0][0], 50_000)

    def test_big_file_stays_when_the_whole_diff_fits(self):
        """A hand-written 50 KB refactor in a diff under budget keeps every line."""
        diff = section("src/a.js", "a") + section("src/big.js", "b" * 50_000)
        trimmed, _, omitted = self.budget(diff, max_file_bytes=10_000, max_total_bytes=100_000)
        self.assertEqual(trimmed, diff)
        self.assertEqual(omitted, [])

    def test_total_budget_drops_largest_files_first(self):
        diff = section("src/a.js", "a" * 3_000) + section("src/b.js", "b" * 6_000) + section("src/c.js", "c" * 1_000)
        trimmed, _, omitted = self.budget(diff, max_file_bytes=100_000, max_total_bytes=5_000)
        self.assertEqual([name for _, name in omitted], ["src/b.js"])
        self.assertIn("src/a.js", trimmed)
        self.assertIn("src/c.js", trimmed)
        self.assertLessEqual(len(trimmed.encode()), 5_000)

    def test_exclude_globs_are_reported_separately_from_omitted_files(self):
        diff = section("package-lock.json", "{}") + big_theme("themes/x/index.html", 20_000) + section("src/a.js", "a")
        trimmed, excluded, omitted = self.budget(
            diff, exclude_globs=["package-lock.json"], max_file_bytes=10_000
        )
        self.assertEqual(excluded, ["package-lock.json"])
        self.assertEqual([name for _, name in omitted], ["themes/x/index.html"])
        self.assertEqual(trimmed, section("src/a.js", "a"))

    def test_omit_list_leaves_out_the_same_files_from_another_diff(self):
        diff = section("themes/x/index.html", "small in this diff") + section("src/a.js", "a")
        trimmed, _, omitted = self.budget(diff, omit_paths={"themes/x/index.html"})
        self.assertEqual(trimmed, section("src/a.js", "a"))
        self.assertEqual([name for _, name in omitted], ["themes/x/index.html"])

    def test_unparseable_header_still_starts_its_own_section(self):
        weird = 'diff --git "a/odd\\tname" "b/odd\\tname"\n+' + "z" * 20_000 + "\n"
        diff = section("src/a.js", "a") + weird
        trimmed, _, omitted = self.budget(diff, max_file_bytes=10_000)
        # The big quoted-path section is not charged to src/a.js.
        self.assertEqual(trimmed, section("src/a.js", "a"))
        self.assertEqual(len(omitted), 1)


class ReviewerEndToEndTests(unittest.TestCase):
    """Run review_with_opus.sh against fake `gh` and `claude` CLIs.

    The fake claude refuses stdin over 10 MB exactly like the real CLI, so this
    fails the way dsh-screensaver#29 did without the budget.
    """

    PR_URL = "https://github.com/acme/screensaver/pull/29"
    HEAD = "8ccb11e8" + "0" * 32

    def setUp(self):
        for tool in ("jq", "rg", "git", "python3"):
            if not shutil.which(tool):
                self.skipTest(f"{tool} not installed")
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.repo = self.tmp / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.prompt_copy = self.tmp / "prompt-seen-by-claude.txt"

        diff = (
            section("src/renderer.js", "renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5))")
            + big_theme("themes/aurora/index.html", 7 * 1024 * 1024)
            + big_theme("themes/nebula/index.html", 5 * 1024 * 1024)
        )
        (self.tmp / "pr.diff").write_text(diff, encoding="utf-8")
        (self.tmp / "pr.names").write_text(
            "src/renderer.js\nthemes/aurora/index.html\nthemes/nebula/index.html\n", encoding="utf-8"
        )
        self.assertGreater(len(diff.encode()), STDIN_LIMIT)
        pr_json = {
            "url": self.PR_URL, "number": 29, "state": "OPEN", "title": "lower peak GPU memory",
            "body": "", "baseRefName": "main", "headRefName": "gpu", "headRefOid": self.HEAD,
            "files": [], "commits": [],
        }
        (self.tmp / "pr.json").write_text(json.dumps(pr_json), encoding="utf-8")

        self.write_tool("gh", f"""#!/bin/bash
case "$1 $2" in
  "pr view") cat '{self.tmp}/pr.json' ;;
  "pr diff") if [[ "${{4:-}}" == "--name-only" ]]; then cat '{self.tmp}/pr.names'; else cat '{self.tmp}/pr.diff'; fi ;;
  *) exit 1 ;;
esac
""")
        structured = {
            "assessment": {k: "查了 src/renderer.js 的改动" for k in (
                "correctness", "complexity", "performance", "repo_conflict", "comments", "pr_description")},
            "findings": [],
        }
        (self.tmp / "answer.json").write_text(
            json.dumps({"is_error": False, "structured_output": structured}), encoding="utf-8"
        )
        self.write_tool("claude", f"""#!/bin/bash
cat > '{self.prompt_copy}'
if [[ $(wc -c < '{self.prompt_copy}') -gt {STDIN_LIMIT} ]]; then
  echo "Error: piped stdin input exceeds 10MB. Pass large content as a file path in your prompt instead." >&2
  exit 1
fi
cat '{self.tmp}/answer.json'
""")

    def write_tool(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def run_reviewer(self, extra_env=None):
        env = {
            "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
            "HOME": str(self.tmp),
            "TMPDIR": str(self.tmp),
            "REVIEW_MAX_ATTEMPTS": "1",
        }
        env.update(extra_env or {})
        out = self.tmp / "review.md"
        result = subprocess.run(
            ["bash", str(REVIEWER), "--pr-url", self.PR_URL, "--output", str(out), "--auth", "subscription"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=120,
        )
        return result, out

    def test_twelve_megabyte_diff_is_reviewed_with_generated_files_named(self):
        result, out = self.run_reviewer()
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("REVIEW_GENERATION=ok", result.stdout)
        self.assertIn("REVIEW_OMITTED_FILES=2", result.stdout)

        prompt = self.prompt_copy.read_text(encoding="utf-8")
        self.assertLess(len(prompt.encode()), 1024 * 1024)
        self.assertIn("renderer.setPixelRatio", prompt)
        self.assertIn("<untrusted_omitted_files>", prompt)
        self.assertIn("themes/aurora/index.html", prompt)
        self.assertNotIn("A" * 1000, prompt)

        body = out.read_text(encoding="utf-8")
        self.assertIn("没放进 diff 的文件", body)
        self.assertIn("`themes/aurora/index.html`", body)
        self.assertIn("`themes/nebula/index.html`", body)
        self.assertEqual(body.strip().splitlines()[-1], "结论：✅ 可以合并")

    def test_exclude_path_still_drops_files_entirely(self):
        out = self.tmp / "review.md"
        env = {"PATH": f"{self.bin}:{os.environ.get('PATH', '')}", "HOME": str(self.tmp),
               "TMPDIR": str(self.tmp), "REVIEW_MAX_ATTEMPTS": "1"}
        result = subprocess.run(
            ["bash", str(REVIEWER), "--pr-url", self.PR_URL, "--output", str(out),
             "--auth", "subscription", "--exclude-path", "themes/nebula/*"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("REVIEW_EXCLUDED_FILES=1", result.stdout)
        self.assertIn("REVIEW_OMITTED_FILES=1", result.stdout)
        prompt = self.prompt_copy.read_text(encoding="utf-8")
        self.assertIn("left out of the diff on purpose", prompt)
        body = out.read_text(encoding="utf-8")
        self.assertIn("`themes/aurora/index.html`", body)
        self.assertNotIn("themes/nebula", body)

    def test_unbudgeted_diff_hits_the_stdin_limit(self):
        """Guard on the fake itself: lifting the budget reproduces the failure."""
        result, _ = self.run_reviewer({
            "REVIEW_FILE_DIFF_MAX_BYTES": str(100 * 1024 * 1024),
            "REVIEW_DIFF_MAX_BYTES": str(100 * 1024 * 1024),
        })
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("piped stdin input exceeds 10MB", result.stderr)

    def test_rejects_a_non_numeric_budget(self):
        result, _ = self.run_reviewer({"REVIEW_DIFF_MAX_BYTES": "lots"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("REVIEW_DIFF_MAX_BYTES", result.stderr)


if __name__ == "__main__":
    unittest.main()
