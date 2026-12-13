import unittest
from unittest.mock import patch

import release
from review import complete, needs_review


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

    @patch("release.run")
    @patch("release.api")
    def test_prepare_uses_develop_and_only_edits_version(self, api, run):
        import base64
        import json
        project = b"<Project><Version>1.3.0</Version></Project>"
        blob = {"content": base64.b64encode(project), "sha": "file"}
        api.side_effect = [{"object": {"sha": s}} for s in ("base", "head")] + [
            {"commit": {"tree": {"sha": s}}} for s in ("A", "B")
        ] + [blob, blob, {}, {"html_url": "test"}]
        release.prepare("patch", False)
        self.assertEqual(api.call_args_list[6].args[1], {"ref": "refs/heads/release/v1.3.1", "sha": "head"})
        self.assertEqual(api.call_args.args[1]["base"], "develop")
        data = json.loads(run.call_args.kwargs["data"])
        self.assertEqual(base64.b64decode(data["content"]), project.replace(b"1.3.0", b"1.3.1"))

    def test_review_policy(self):
        self.assertTrue(needs_review("develop", [], 1, False))
        self.assertFalse(needs_review("main", ["README.md"], 1, False))
        self.assertTrue(needs_review("main", [], 2, False))
        self.assertTrue(needs_review("main", ["src/Services/RenameService.cs"], 1, False))
        self.assertTrue(needs_review("main", [], 1, True))

    def test_review_identity_and_head(self):
        comment = {"id": 1, "updated_at": "2026-12-13T00:00:00Z", "user": {"id": 199175422}, "body":
                   '<!-- codex-review-state:v1 {"code_review":{"commit_sha":"abc",'
                   '"status":"completed","has_unresolved_findings":false}} -->'}
        self.assertTrue(complete([comment], "abc"))
        newer = dict(comment, id=2, body=comment["body"].replace("false", "true"))
        self.assertFalse(complete([comment, newer], "abc"))
        self.assertFalse(complete([newer, comment], "abc"))
        resolved = dict(comment, updated_at="2026-12-13T00:01:00Z")
        self.assertTrue(complete([newer, resolved], "abc"))
        running = dict(comment, id=3, body=comment["body"].replace("completed", "running"))
        self.assertFalse(complete([comment, running], "abc"))
        self.assertFalse(complete([comment], "old"))
        self.assertFalse(complete([dict(comment, user={"id": 1})], "abc"))


if __name__ == "__main__":
    unittest.main()
