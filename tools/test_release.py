import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import release


PROJECT = Path(release.PROJECT)
ORIGINAL = b"<Project>\r\n<Version>1.3.7</Version>\r\n</Project>\r\n"
BRANCH = "release/v1.3.8"
TAG = "refs/tags/v1.3.8"
run = release.run


def git(*args):
    return run("git", *args)


def commit(message):
    git("add", ".")
    git("commit", "-qm", message)
    return git("rev-parse", "HEAD")


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        environment = patch.dict(os.environ)
        environment.start()
        cls.addClassCleanup(environment.stop)
        for key in list(os.environ):
            if key.startswith("GIT_"):
                del os.environ[key]
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.addClassCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        git("init", "-q", "-b", "main")
        for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid"),
                           ("core.autocrlf", "false"), ("commit.gpgSign", "false"),
                           ("core.hooksPath", ".no-hooks")):
            git("config", key, value)
        PROJECT.parent.mkdir()
        PROJECT.write_bytes(ORIGINAL)
        cls.main = commit("base")
        git("switch", "-qc", "develop")
        for name in ("one", "two"):
            (Path("src") / name).write_bytes(b"change")
            cls.head = commit("fix#1: " + name)
        cls.blob = git("rev-parse", f"HEAD:{release.PROJECT}")

    def setUp(self):
        self.refs = {"refs/heads/main": self.main, "refs/heads/develop": self.head}
        self.files = {self.main: ORIGINAL, self.head: ORIGINAL}
        self.writes = []
        self.pulls = []
        self.failure = None
        mock = patch("release.run", self.request)
        mock.start()
        self.addCleanup(mock.stop)

    def request(self, command, *args, data=None):
        if command == "git":
            return git(*args)
        self.assertEqual((command, args[0]), ("gh", "api"))
        path = next(a for a in args if a.startswith("repos/")).split("/", 3)[3]
        if data is None:
            return json.dumps(self.read(path))
        payload = json.loads(data)
        self.writes.append((path, payload))
        if path == self.failure:
            raise subprocess.CalledProcessError(1, "gh")
        if path == "git/refs":
            self.assertNotIn(payload["ref"], self.refs)
            self.refs[payload["ref"]] = payload["sha"]
            return "{}"
        if path == "pulls":
            self.pulls.append({"html_url": "test/pr"})
            return json.dumps(self.pulls[0])
        self.assertEqual(path, "contents/" + release.PROJECT)
        self.assertIn("PUT", args)
        self.assertEqual(payload["sha"], self.blob)
        ref = "refs/heads/" + payload["branch"]
        self.assertEqual(self.refs[ref], self.head)
        self.files["version"] = base64.b64decode(payload["content"])
        self.refs[ref] = "version"
        if self.failure in ("develop", BRANCH):
            self.refs["refs/heads/" + self.failure] = "changed"
        parent = "other" if self.failure == "parent" else self.head
        return json.dumps({"commit": {"sha": "version", "parents": [{"sha": parent}]}})

    def read(self, path):
        if path.startswith("git/ref/"):
            return {"object": {"sha": self.refs["refs/" + path[len("git/ref/"):]]}}
        if path.startswith("git/matching-refs/"):
            prefix = "refs/" + path[len("git/matching-refs/"):]
            return [{"ref": ref, "object": {"sha": sha}}
                    for ref, sha in self.refs.items() if ref.startswith(prefix)]
        if path.startswith("pulls?"):
            return self.pulls
        if path.startswith("contents/"):
            content = self.files[path.split("?ref=")[1]]
            return {"sha": self.blob, "content": base64.b64encode(content).decode()}
        if path == "commits/version":
            return {"parents": [{"sha": self.head}],
                    "files": [{"filename": release.PROJECT, "status": "modified"}]}
        if path.startswith("commits/"):
            return {"commit": {"tree": {"sha": path.split("/")[1]}}}
        self.fail(path)

    def test_prepare_through_merge_and_tag(self):
        release.prepare("patch", True)
        self.assertEqual(self.writes, [])
        release.prepare("patch", False)
        self.assertEqual(self.files["version"], ORIGINAL.replace(b"1.3.7", b"1.3.8"))
        path, pr = self.writes[-1]
        self.assertEqual((path, pr["head"], pr["base"]), ("pulls", BRANCH, "develop"))
        git("switch", "-qc", BRANCH, self.head)
        PROJECT.write_bytes(self.files["version"])
        commit(pr["title"])
        git("switch", "-q", "develop")
        git("merge", "-q", "--squash", BRANCH)
        candidate = commit(pr["title"])
        git("switch", "-q", "main")
        git("merge", "-q", "--no-ff", "-m", "batch", "develop")
        merge = git("rev-parse", "HEAD")
        self.assertEqual(git("show", "-s", "--format=%P", merge), f"{self.main} {candidate}")
        git("diff", "--exit-code", merge, candidate)
        self.assertEqual(release.verify(self.main, candidate, merge), "v1.3.8")
        with self.assertRaisesRegex(ValueError, "differs"):
            release.verify(self.main, self.head, merge)
        with self.assertRaisesRegex(ValueError, "merge commit"):
            release.finish(candidate)
        self.assertEqual(len(self.writes), 3)
        self.failure = "git/refs"
        with self.assertRaisesRegex(RuntimeError, merge):
            release.finish(merge)
        self.failure = None
        self.refs[TAG + "0"] = "other"
        release.finish(merge)
        self.assertEqual(self.writes[-1], ("git/refs", {"ref": TAG, "sha": merge}))
        release.finish(merge)
        self.refs[TAG] = candidate
        with self.assertRaisesRegex(ValueError, "different commit"):
            release.finish(merge)
        self.assertEqual(len(self.writes), 5)

    def test_docs_skip_version_and_tag(self):
        for paths in (("README.md",), ("AGENTS.md",), ("README.md", "AGENTS.md"), ("GIT_CONVENTION.md",)):
            with self.subTest(paths=paths):
                git("switch", "-q", "--detach", self.main)
                for name in paths:
                    Path(name).write_text("notes")
                head = commit("docs#2: notes")
                self.refs["refs/heads/develop"] = head
                self.files[head] = ORIGINAL
                release.prepare("patch", True)
                release.prepare("patch", False)
                self.assertIsNone(release.verify(self.main, head, head))
                git("switch", "-q", "--detach", self.main)
                git("merge", "-q", "--no-ff", "-m", "docs", head)
                release.finish(git("rev-parse", "HEAD"))
                self.assertEqual(self.writes, [])

    def test_same_version_rejects_empty_and_mixed_changes(self):
        with self.assertRaisesRegex(ValueError, "No changes"):
            release.verify(self.main, self.main, self.main)
        for extra in (" README.md", "src/README.md", "src/App.cs", "tools/release.py", ".github/workflows/windows.yml"):
            with self.subTest(extra=extra):
                git("switch", "-q", "--detach", self.main)
                Path("README.md").write_text("notes")
                Path(extra).parent.mkdir(parents=True, exist_ok=True)
                Path(extra).write_text("other")
                head = commit("docs#2: mixed")
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    release.verify(self.main, head, head)

    def test_task_types_and_paths(self):
        for kind in ("feat", "fix", "refactor", "perf", "build", "chore"):
            self.assertTrue(release.task_bumps("x", f"{kind}#12: change", [("src/App.cs", b"")]))
        for kind, path in (("test", "tests/Test.cs"), ("ci", "tools/release.py"),
                           ("build", "tests/Test.csproj"), ("chore", ".gitignore"),
                           ("docs", "docs/Guide.md")):
            self.assertFalse(release.task_bumps("x", f"{kind}#1: keep", [(path, b"")]))
        for title in ("ci#2: wrong", "docs#3: wrong", "test#4: wrong", "ui#1: old",
                      "ux#1: old", "fix: missing", "fix#0: bad", "release: v1.3.1"):
            with self.assertRaises(ValueError):
                release.task_bumps("x", title, [("src/App.cs", b"")])

    def test_mixed_batch_checks_every_task(self):
        git("switch", "-q", "--detach", self.main)
        Path("README.md").write_text("notes")
        commit("docs#2: notes")
        Path("src/App.cs").write_text("app")
        product = commit("feat#3: app")
        self.assertFalse(release.preserves_version(self.main, product))
        with self.assertRaisesRegex(ValueError, "increment"):
            release.verify(self.main, product, product)
        Path("src/App.cs").write_text("oops")
        invalid = commit("docs#4: wrong")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            release.preserves_version(self.main, invalid)

    def test_style_and_revert(self):
        git("switch", "-q", "--detach", self.main)
        app = Path("src/App.cs")
        app.write_text('var s = "a b";')
        product = commit("feat#1: app")
        app.write_text('    var s = "a b";')
        style = commit("style#2: indent")
        self.assertTrue(release.preserves_version(product, style))
        app.write_text('    var s = "ab";')
        invalid = commit("style#3: literal")
        with self.assertRaises(ValueError):
            release.preserves_version(style, invalid)
        for target, keep in ((style, True), (product, False)):
            git("switch", "-q", "--detach", target)
            git("revert", "--no-commit", target)
            reverted = commit(f"revert#5: undo\n\nReverts: {target}")
            self.assertEqual(release.preserves_version(target, reverted), keep)
        app.write_text("not an inverse")
        wrong = commit(f"revert#6: wrong\n\nReverts: {product}")
        with self.assertRaisesRegex(ValueError, "inverse"):
            release.preserves_version(reverted, wrong)

    def test_docs_cannot_force_release(self):
        git("switch", "-q", "--detach", self.main)
        Path("GIT_CONVENTION.md").write_text("rules")
        commit("docs#31: rules")
        PROJECT.write_bytes(ORIGINAL.replace(b"1.3.7", b"1.3.8"))
        head = commit("release: v1.3.8")
        with self.assertRaisesRegex(ValueError, "keep"):
            release.verify(self.main, head, head)

    def test_task_pr_and_version_only_net_change(self):
        git("switch", "-q", "--detach", self.main)
        Path("README.md").write_text("notes")
        docs = commit("docs#1: notes")
        release.check_task(self.main, docs, "docs#1: notes", "")
        for title in ("docs: notes", "fix#1: notes", "release: v1.3.8"):
            with self.assertRaises(ValueError):
                release.check_task(self.main, docs, title, "")
        PROJECT.write_bytes(ORIGINAL.replace(b"1.3.7", b"1.3.8"))
        marker = commit("release: v1.3.8")
        with self.assertRaisesRegex(ValueError, "keep"):
            release.check_task(docs, marker, "release: v1.3.8", "", self.main)
        with self.assertRaises(ValueError):
            release.check_task(docs, marker, "build#1: version", "")
        git("revert", "--no-commit", docs)
        reverted = commit(f"revert#2: undo\n\nReverts: {docs}")
        with self.assertRaisesRegex(ValueError, "No changes"):
            release.verify(self.main, reverted, reverted)

    def test_legacy_revert_and_literal_indentation(self):
        git("switch", "-q", "--detach", self.main)
        app = Path("src/App.cs")
        app.write_text('var pattern = @"abc";\nRun();')
        old = commit("fix(app): old")
        app.write_text('var pattern = @"abc";\n    Run();')
        style = commit("style#2: indent")
        self.assertTrue(release.preserves_version(old, style))
        git("switch", "-q", "--detach", old)
        git("revert", "--no-commit", old)
        reverted = commit(f"revert#3: undo\n\nReverts: {old}")
        self.assertFalse(release.preserves_version(old, reverted))
        app.write_text('var pattern = @"abc\nvalue";')
        start = commit("fix#4: multiline")
        app.write_text('var pattern = @"abc\n  value";')
        end = commit("style#5: indent")
        with self.assertRaises(ValueError):
            release.preserves_version(start, end)

    def test_task_version_uses_main_and_rejects_jumps(self):
        for number in ("1.3.8", "1.3.9", "1.3.6"):
            git("switch", "-q", "--detach", self.head)
            PROJECT.write_bytes(ORIGINAL.replace(b"1.3.7", number.encode()))
            title = "release: v" + number
            head = commit(title)
            if number == "1.3.8":
                release.check_task(self.head, head, title, "", self.main)
            else:
                with self.assertRaisesRegex(ValueError, "increment"):
                    release.check_task(self.head, head, title, "", self.main)

    def test_squashed_revert_without_body(self):
        git("switch", "-q", "--detach", self.head)
        git("revert", "--no-commit", self.head)
        title = "revert#7: undo"
        head = commit(title)
        with self.assertRaisesRegex(ValueError, "Reverts"):
            release.check_task(self.head, head, title, "")
        release.check_task(self.head, head, title, "Reverts: " + self.head)
        self.assertFalse(release.preserves_version(self.head, head))

    def test_cancel_pending_release_only_to_main(self):
        task = git("rev-parse", self.head + "^1")
        git("switch", "-q", "--detach", task)
        PROJECT.write_bytes(ORIGINAL.replace(b"1.3.7", b"1.3.8"))
        commit("release: v1.3.8")
        git("revert", "--no-commit", task)
        base = commit(f"revert#8: undo\n\nReverts: {task}")
        PROJECT.write_bytes(ORIGINAL)
        reset = commit("release: v1.3.7")
        release.check_task(base, reset, "release: v1.3.7", "", self.main)
        with self.assertRaises(ValueError):
            release.check_task(base, reset, "chore#9: reset", "", self.main)
        with self.assertRaisesRegex(ValueError, "No changes"):
            release.verify(self.main, reset, reset)
        PROJECT.write_bytes(ORIGINAL.replace(b"1.3.7", b"1.3.6"))
        wrong = commit("release: v1.3.6")
        with self.assertRaisesRegex(ValueError, "already exists"):
            release.check_task(base, wrong, "release: v1.3.6", "", self.main)

    def test_comment_cannot_consume_multiline_opener(self):
        git("switch", "-q", "--detach", self.main)
        app = Path("src/App.cs")
        source = 'string s = /* @" */ @"first\nvalue";'
        app.write_text(source)
        first = commit("feat#1: literal")
        app.write_text(source.replace("value", "  value"))
        end = commit("style#2: indent")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            release.preserves_version(first, end)

    def test_revert_preserves_later_edits_in_the_same_file(self):
        git("switch", "-q", "--detach", self.main)
        app = Path("src/App.cs")
        app.write_text("before\n" + "line\n" * 15 + "last\n")
        commit("feat#1: original")
        app.write_text(app.read_text().replace("before", "after"))
        target = commit("fix#2: first")
        app.write_text(app.read_text().replace("last", "later"))
        base = commit("fix#3: last")
        git("revert", "--no-commit", target)
        head = commit(f"revert#4: first\n\nReverts: {target}")
        self.assertIn("later", app.read_text())
        release.check_task(base, head, "revert#4: first", "Reverts: " + target)
        self.assertFalse(release.preserves_version(base, head))

    def test_squash_revert_after_file_rename(self):
        git("switch", "-q", "--detach", self.main)
        old = Path("src/Old.cs")
        old.write_text("before")
        commit("feat#1: old")
        old.write_text("after")
        target = commit("fix#2: edit")
        old.rename("src/New.cs")
        base = commit("refactor#3: rename")
        git("revert", "--no-commit", target)
        head = commit("revert#4: restore")
        self.assertFalse(release.preserves_version(base, head))
        with patch("release.raw_diff", return_value=b"other"), patch("release.subprocess.run") as command:
            command.return_value.returncode = 129
            with self.assertRaisesRegex(RuntimeError, "Git 2.40"):
                release.reverses(head, target, b"inverse")

    def test_revert_after_move_into_product_bumps_version(self):
        git("switch", "-q", "--detach", self.main)
        Path("tests").mkdir(exist_ok=True)
        source = Path("tests/Formatter.cs")
        source.write_text("before")
        commit("test#1: create")
        source.write_text("after")
        target = commit("test#2: update")
        source.rename("src/Formatter.cs")
        base = commit("refactor#3: move")
        git("revert", "--no-commit", target)
        head = commit(f"revert#4: undo\n\nReverts: {target}")
        self.assertFalse(release.preserves_version(base, head))

    def test_invalid_batches_never_write(self):
        self.refs["refs/heads/develop"] = self.main
        with self.assertRaisesRegex(ValueError, "No changes"):
            release.prepare("patch", False)
        self.refs["refs/heads/develop"] = self.head
        for content in (b"<Project/>", ORIGINAL * 2, ORIGINAL.replace(b"1.3.7", b"1.3.8")):
            self.files[self.head] = content
            with self.assertRaises(ValueError):
                release.prepare("patch", False)
        self.assertEqual(self.writes, [])

    def test_branch_creation_failure(self):
        self.failure = "git/refs"
        with self.assertRaisesRegex(RuntimeError, "branch creation.*minor --dry-run"):
            release.prepare("minor", False)
        self.assertEqual(self.writes, [("git/refs", {"ref": "refs/heads/release/v1.4.0", "sha": self.head})])
        self.failure = None
        release.prepare("major", False)
        self.assertEqual(self.files["version"], ORIGINAL.replace(b"1.3.7", b"2.0.0"))

    def test_branch_only(self):
        self.failure = "contents/" + release.PROJECT
        with self.assertRaisesRegex(RuntimeError, "Version update.*--dry-run"):
            release.prepare("patch", False)
        with self.assertRaisesRegex(ValueError, "Branch only"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 2)

    def test_pr_failure(self):
        self.failure = "pulls"
        with self.assertRaisesRegex(RuntimeError, "PR creation.*--dry-run"):
            release.prepare("patch", False)
        with self.assertRaisesRegex(ValueError, "Version updated"):
            release.prepare("patch", True)
        self.files["version"] += b"unrelated change"
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 3)

    def test_open_pr(self):
        release.prepare("patch", False)
        with self.assertRaisesRegex(ValueError, "test/pr"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 3)

    def test_changed_develop(self):
        self.failure = "develop"
        with self.assertRaisesRegex(ValueError, "Candidate changed"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 2)

    def test_intervening_commit(self):
        self.failure = "parent"
        with self.assertRaisesRegex(ValueError, "Candidate changed"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 2)

    def test_changed_release(self):
        self.failure = BRANCH
        with self.assertRaisesRegex(ValueError, "Candidate changed"):
            release.prepare("patch", False)
        self.assertEqual(len(self.writes), 2)


if __name__ == "__main__":
    unittest.main()
