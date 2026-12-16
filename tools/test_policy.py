import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import release
from review import Review, integration_changes, needs_review, poll, review_state


class PolicyTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(release.bump("1.3.0", "patch"), "1.3.1")
        self.assertEqual(release.bump("1.3.7", "minor"), "1.4.0")
        self.assertEqual(release.bump("1.3.7", "major"), "2.0.0")
        self.assertFalse(release.check_version(release.BOOTSTRAP, "1.3.0", "1.3.0"))
        for bad in ("1.3.0", "1.2.9", "1.3.2"):
            with self.assertRaises(ValueError):
                release.check_version("normal", "1.3.0", bad)

    @patch("release.api")
    def test_tag_retries_never_move_tags(self, api):
        release.ensure_tag(None, "sha", True)
        api.assert_not_called()
        api.return_value = []
        release.ensure_tag("v1.3.1", "sha", True)
        api.assert_called_with("git/refs", {"ref": "refs/tags/v1.3.1", "sha": "sha"})
        api.return_value = [{"ref": "refs/tags/v1.3.1", "object": {"sha": "sha"}}]
        release.ensure_tag("v1.3.1", "sha", True)
        with self.assertRaises(ValueError):
            release.ensure_tag("v1.3.1", "other", True)

    @patch("release.preserves_version", lambda *_: False)
    @patch("release.run")
    @patch("release.api")
    def test_prepare_uses_develop_and_only_edits_version(self, api, run):
        import base64
        import json
        project = b"<Project><Version>1.3.0</Version></Project>"
        blob = {"content": base64.b64encode(project), "sha": "file"}
        api.side_effect = [{"object": {"sha": s}} for s in ("base", "head")] + [
            {"commit": {"tree": {"sha": s}}} for s in ("A", "B")
        ] + [blob, blob, [], {}, {"object": {"sha": "version"}},
                  {"object": {"sha": "head"}}, {"html_url": "test"}]
        run.return_value = '{"commit":{"sha":"version","parents":[{"sha":"head"}]}}'
        release.prepare("patch", False)
        self.assertEqual(api.call_args_list[7].args[1], {"ref": "refs/heads/release/v1.3.1", "sha": "head"})
        self.assertEqual(api.call_args.args[1]["base"], "develop")
        data = json.loads(run.call_args.kwargs["data"])
        self.assertEqual(base64.b64decode(data["content"]), project.replace(b"1.3.0", b"1.3.1"))

    def test_review_policy(self):
        self.assertTrue(needs_review("develop", [], 1, False))
        self.assertFalse(needs_review("main", ["README.md"], 1, False))
        self.assertTrue(needs_review("main", [], 2, False))
        self.assertTrue(needs_review("main", ["src/Services/RenameService.cs"], 1, False))
        self.assertTrue(needs_review("main", [], 1, True))
        for path in ("src/Views/FileListControl.xaml.cs", "src/Views/RenameWindow.xaml", release.PROJECT):
            self.assertTrue(needs_review("main", [path], 1, False))

    def test_review_states(self):
        good = {"id": 1, "updated_at": "2026-12-13T00:00:00Z", "user": {"id": 199175422}, "body":
                '<!-- codex-review-state:v1 {"code_review":{"commit_sha":"abc",'
                '"status":"completed","has_unresolved_findings":false}} -->'}
        body = good["body"]
        findings = dict(good, id=2, body=body.replace("false", "true"))
        resolved = dict(good, updated_at="2026-12-13T00:01:00Z")
        stale = dict(good, id=3, body=body.replace("abc", "old"))
        running = dict(good, id=3, body=body.replace("completed", "running"))
        cases = [
            ([], Review.MISSING),
            ([dict(good, user={"id": 1})], Review.MISSING),
            ([good], Review.COMPLETE),
            ([stale], Review.STALE),
            ([good, stale], Review.COMPLETE),
            ([good, findings], Review.FINDINGS),
            ([findings, good], Review.FINDINGS),
            ([findings, resolved], Review.COMPLETE),
            ([good, running], Review.RUNNING),
            ([good, dict(good, id=2, body="<!-- codex-review-receipt:v1 {} -->")], Review.COMPLETE),
        ]
        for bad in ("<!-- codex-pull-request-review-summary -->", body.replace("v1", "v2"),
                    body.replace("false", "null"), body.replace("false", "0"),
                    body.replace("completed", "unknown"), body.replace("commit_sha", "other"),
                    body.replace("false", ""), body + body):
            broken = dict(good, id=2, body=bad)
            cases.extend([([good, broken], Review.MALFORMED), ([broken, resolved], Review.COMPLETE)])
        for comments, expected in cases:
            with self.subTest(comments=comments):
                self.assertEqual(review_state(comments, "abc"), expected)

    @patch("review.run")
    def test_review_api_retry(self, run):
        run.side_effect = [subprocess.CalledProcessError(1, "gh"), "not JSON", "{}", "[[]]"]
        for expected in (Review.API_ERROR, Review.API_ERROR, Review.API_ERROR, Review.MISSING):
            self.assertEqual(poll("url", "abc"), expected)

    def test_integration_history(self):
        def git(*args):
            return release.run("git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                               "-c", "commit.gpgSign=false", "-c", "core.autocrlf=false", *args)

        def commit(title):
            git("add", "-A")
            git("commit", "-qm", title)

        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                git("init", "-q")
                project = Path(release.PROJECT)
                view = Path("src/Views/RenameWindow.xaml")
                view.parent.mkdir(parents=True)
                view.write_bytes(b"<Window/>")
                original = b"<Project><Version>1.3.0</Version></Project>\n"
                project.write_bytes(original)
                commit("base")
                Path("README.md").write_bytes(b"doc")
                commit("docs")
                updated = original.replace(b"1.3.0", b"1.3.1")
                project.write_bytes(updated)
                commit("release: v1.3.1 (#10)")
                self.assertEqual(integration_changes("HEAD~2", "HEAD"), ({"README.md"}, 1))
                project.write_bytes(updated.replace(b"1.3.1", b"1.3.2") + b" ")
                commit("release: v1.3.2")
                self.assertEqual(integration_changes("HEAD^", "HEAD"), ({release.PROJECT}, 1))
                project.write_bytes(project.read_bytes().replace(b"1.3.2", b"1.3.3"))
                commit("release: v1.3.4")
                self.assertEqual(integration_changes("HEAD^", "HEAD"), ({release.PROJECT}, 1))
                view.rename("sample.xaml")
                commit("release: v1.3.4")
                files, tasks = integration_changes("HEAD^", "HEAD")
                self.assertEqual(tasks, 1)
                self.assertTrue(needs_review("main", files, tasks, False))
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
