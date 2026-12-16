"""Prepare a version PR with gh, validate the release tree, and tag a completed merge."""
import argparse
import base64
import json
import re
import subprocess

REPO = "lsj1206/TagNamer"
PROJECT = "src/TagNamer.csproj"
# Only the rollout from the pre-automation main may retain v1.3.0.
BOOTSTRAP = "7db131eaaa276ffde2b8b63085b246ce197c1cc7"
VERSION = re.compile(r"<Version>((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))</Version>")


def run(*args, data=None):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE,
                          check=True).stdout.decode("utf-8").strip()


def api(path, payload=None):
    args = ["gh", "api", f"repos/{REPO}/{path}"]
    if payload is None:
        return json.loads(run(*args))
    return json.loads(run(*args, "-X", "POST", "--input", "-", data=json.dumps(payload).encode()))


def version(text):
    values = VERSION.findall(text)
    if len(values) != 1:
        raise ValueError("Expected exactly one numeric Version in " + PROJECT)
    return values[0]


def bump(current, part):
    numbers = list(map(int, current.split(".")))
    index = ("major", "minor", "patch").index(part)
    numbers[index] += 1
    numbers[index+1:] = [0] * (2 - index)
    return ".".join(map(str, numbers))


def check_version(base, previous, candidate):
    if base == BOOTSTRAP and candidate == "1.3.0":
        return False
    if candidate not in {bump(previous, part) for part in ("major", "minor", "patch")}:
        raise ValueError("Prepare one version increment before merging develop into main")
    return True


def ref_sha(name):
    refs = api(f"git/matching-refs/{name}")
    return next((r["object"]["sha"] for r in refs if r["ref"] == f"refs/{name}"), None)


def project(sha):
    blob = api(f"contents/{PROJECT}?ref={sha}")
    return base64.b64decode(blob["content"]).decode("utf-8"), blob["sha"]


def recovery(branch, tip, head, updated, title):
    pulls = api(f"pulls?state=open&base=develop&head={REPO.split('/')[0]}:{branch}")
    if pulls:
        return f"Inspect existing PR {pulls[0]['html_url']} and verify its diff against develop {head}"
    if tip == head:
        return f"Branch only. Update just Version in {PROJECT} on {branch} ({title}), then open a PR to develop"
    commit = api(f"commits/{tip}")
    if ([p["sha"] for p in commit["parents"]] == [head]
            and [(f["filename"], f["status"]) for f in commit["files"]] == [(PROJECT, "modified")]
            and project(tip)[0] == updated):
        return f"Version updated. Review {tip}, then open PR '{title}' from {branch} to develop"
    return f"Unexpected branch state at {tip}. Compare with develop {head} and review the batch again"


def version_only(subject, metadata):
    title = re.fullmatch(r"release: v([0-9]+\.[0-9]+\.[0-9]+)(?: \(#[0-9]+\))?", subject)
    old_mode, new_mode, before, after, status = metadata.split()
    if not title or status != b"M" or old_mode != b":100644" or new_mode != b"100644":
        return False
    try:
        old, new = (subprocess.check_output(["git", "cat-file", "blob", blob.decode()]).decode()
                    for blob in (before, after))
        return (version(old) != version(new) == title[1]
                and VERSION.sub(f"<Version>{title[1]}</Version>", old) == new)
    except ValueError:
        return False


def raw_diff(before, after):
    return subprocess.check_output(["git", "diff", "--raw", "-z", "--no-renames", "--no-abbrev",
                                    "--ignore-submodules=none", before, after, "--"])


def changed_files(before, after):
    diff = raw_diff(before, after).split(b"\0")
    return [(path.decode(errors="surrogateescape"), meta)
            for meta, path in zip(diff[::2], diff[1::2])]


def version_delta(title, changes):
    return len(changes) == 1 and changes[0][0] == PROJECT and version_only(title, changes[0][1])


def commit_changes(base, head):
    tasks = []
    log = subprocess.check_output(["git", "log", "--no-show-signature", "--first-parent", "-z", "--format=%H%x00%s",
                                   f"{base}..{head}"]).split(b"\0")
    for sha, subject in zip(log[::2], log[1::2]):
        commit = sha.decode()
        changes = changed_files(commit + "^1", commit)
        title = subject.decode(errors="replace")
        if not version_delta(title, changes):
            tasks.append((commit, title, changes))
    return tasks


PRODUCT_TYPES = {"feat", "fix", "refactor", "perf"}
TASK_TITLE = re.compile(r"([a-z]+)#[1-9][0-9]*: \S.*")


def file_kind(path):
    if path.startswith("src/") or any(part != part.strip() for part in path.split("/")):
        return "product"
    if path.startswith("tests/") or path.startswith("tools/test_"):
        return "test"
    if path.startswith(("tools/", ".github/workflows/", ".github/actions/")):
        return "ci"
    if path.endswith(".md") or path == "LICENSE":
        return "docs"
    if path.startswith(".github/ISSUE_TEMPLATE/") or path in {".gitignore", ".editorconfig"}:
        return "maintenance"
    # Unknown paths can affect packaging, e.g. Directory.Build.props.
    return "product"


def indentation_only(path, metadata):
    old_mode, new_mode, before, after, status = metadata.split()
    if (not path.endswith(".cs") or status != b"M"
            or old_mode != b":100644" or new_mode != b"100644"):
        return False
    lines = []
    for blob in (before, after):
        data = subprocess.check_output(["git", "cat-file", "blob", blob.decode()])
        # Ignore complete single-line verbatim literals when looking for multiline openers.
        markers = re.sub(rb'(?<!\$)@"[^"@\r\n]*"(?!")', b'', data)
        if any(marker in markers for marker in (b'@"', b'@$"', b'"""', b"\0")):
            return False
        lines.append([line.lstrip(b" \t") for line in data.split(b"\n")])
    return lines[0] == lines[1]


def reverses(commit, target, inverse):
    if raw_diff(target + "^1", target) == inverse:
        return True
    # Replay the inverse onto the current parent without changing the worktree.
    result = subprocess.run(["git", "merge-tree", "--write-tree", "--merge-base=" + target,
                             commit + "^1", target + "^1"], stdout=subprocess.PIPE, check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError("Cannot replay revert. Check Git 2.40+ support for merge-tree --merge-base and repository state.")
    return result.returncode == 0 and result.stdout.decode().strip() == run(
        "git", "rev-parse", commit + "^{tree}")


def task_bumps(commit, subject, changes, body=None):
    match = TASK_TITLE.fullmatch(subject)
    if not match or not changes:
        raise ValueError(f"{commit}: expected type#issue: summary and a nonempty change")
    kind = match[1]
    paths = {path for path, _ in changes}
    groups = {file_kind(path) for path in paths}
    if kind in PRODUCT_TYPES and "product" in groups:
        return True
    allowed = {"docs": {"docs"}, "test": {"test", "docs"}, "ci": {"ci", "test", "docs"}}
    if kind in allowed and kind in groups and groups <= allowed[kind]:
        return False
    if kind in {"build", "chore"}:
        return "product" in groups
    if kind == "style" and all(indentation_only(p, m) for p, m in changes):
        return False
    if kind == "revert":
        landed = body is None
        if landed:
            body = run("git", "show", "--no-show-signature", "-s", "--format=%b", commit)
        targets = re.findall(r"^Reverts: ([0-9a-f]{40})$", body.replace("\r", ""), re.MULTILINE)
        inverse = raw_diff(commit, commit + "^1")
        if not targets and landed:
            # A squash may omit its PR description. Match the most recent exact inverse.
            history = run("git", "rev-list", "--first-parent", "--min-parents=1",
                          commit + "^1", "--")
            for sha in history.splitlines():
                if reverses(commit, sha, inverse):
                    targets.append(sha)
                    break
        if len(targets) != 1:
            raise ValueError(f"{commit}: add Reverts: <full SHA> to the commit body")
        target = targets[0]
        if run("git", "merge-base", target, commit + "^1") != target:
            raise ValueError(f"{commit}: revert target is not an ancestor")
        original = commit_changes(target + "^1", target)
        if len(original) != 1 or not reverses(commit, target, inverse):
            raise ValueError(f"{commit}: expected an exact inverse of one task")
        original_paths = {path for path, _ in original[0][2]}
        if "product" in groups and paths != original_paths:
            return True
        if not TASK_TITLE.fullmatch(original[0][1]):
            return any(file_kind(p) == "product" for p, _ in original[0][2])
        return task_bumps(*original[0])
    raise ValueError(f"{commit}: unsupported type or path mismatch for {kind}: {sorted(paths)}")


def check_task(base, head, title, body, main="origin/main"):
    changes = changed_files(base, head)
    if version_delta(title, changes):
        old = version(run("git", "show", f"{main}:{PROJECT}"))
        proposed = version(run("git", "show", f"{head}:{PROJECT}"))
        if proposed == old:
            # Only a pure Version edit can cancel an unpublished release.
            return
        if old != version(run("git", "show", f"{base}:{PROJECT}")):
            raise ValueError("A version change already exists on develop")
        check_version(main, old, proposed)
        if preserves_version(main, base):
            raise ValueError("Non-product batch must keep the existing version")
        return
    if any(path == PROJECT for path, _ in changes):
        if version(run("git", "show", f"{base}:{PROJECT}")) != version(run("git", "show", f"{head}:{PROJECT}")):
            raise ValueError("Use the separate version PR for Version changes")
    task_bumps(head, title, changes, body)


def preserves_version(base, head):
    tasks = commit_changes(base, head)
    net = changed_files(base, head)
    if len(net) == 1 and net[0][0] == PROJECT:
        new = version(run("git", "show", f"{head}:{PROJECT}"))
        if version_delta(f"release: v{new}", net):
            raise ValueError("No changes to release beyond Version")
    if not tasks or not net:
        raise ValueError("No changes to release")
    decisions = [task_bumps(*task) for task in tasks]
    return not any(decisions)


def prepare(part, dry_run):
    main = api("git/ref/heads/main")["object"]["sha"]
    head = api("git/ref/heads/develop")["object"]["sha"]
    if api(f"commits/{main}")["commit"]["tree"]["sha"] == api(f"commits/{head}")["commit"]["tree"]["sha"]:
        raise ValueError("No changes to release")
    old = version(project(main)[0])
    text, blob = project(head)
    if version(text) != old:
        raise ValueError("A version change already exists on develop")
    try:
        unchanged = preserves_version(main, head)
    except subprocess.CalledProcessError as error:
        raise RuntimeError("Fetch origin main and develop before preparing a release") from error
    if unchanged:
        print(f"Keep v{old}. Open a develop to main PR without a version PR or new tag.")
        return
    new = bump(old, part)
    branch = f"release/v{new}"
    print(f"develop {head}: {old} -> {new} ({branch})")
    title = f"release: v{new}"
    updated = VERSION.sub(f"<Version>{new}</Version>", text)
    tip = ref_sha(f"heads/{branch}")
    if tip:
        raise ValueError(f"{branch} exists. " + recovery(branch, tip, head, updated, title))
    if dry_run:
        return

    stage = "branch creation"
    try:
        api("git/refs", {"ref": f"refs/heads/{branch}", "sha": head})
        stage = "Version update"
        result = run("gh", "api", "-X", "PUT", f"repos/{REPO}/contents/{PROJECT}", "--input", "-",
                     data=json.dumps({"branch": branch, "sha": blob, "message": title,
                                      "content": base64.b64encode(updated.encode()).decode()}).encode())
        stage = "candidate verification"
        commit = json.loads(result)["commit"]
        if ([p["sha"] for p in commit["parents"]] != [head]
                or api(f"git/ref/heads/{branch}")["object"]["sha"] != commit["sha"]
                or api("git/ref/heads/develop")["object"]["sha"] != head):
            raise ValueError(f"Candidate changed. Compare {branch} with develop {head} and review again before opening a PR")
        stage = "PR creation"
        pr = api("pulls", {"head": branch, "base": "develop", "title": title,
                           "body": f"Batch {head} · {old} → {new}\nVersion only. Keep task issues open until main."})
        print(pr["html_url"])
    except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError) as error:
        raise RuntimeError(f"Stopped during {stage} on {branch}. Check remote state with "
                           f"python tools/release.py prepare {part} --dry-run before continuing") from error


def verify(base, head, merged):
    if run("git", "rev-parse", f"{merged}^{{tree}}") != run("git", "rev-parse", f"{head}^{{tree}}"):
        raise ValueError("Merge result differs from the reviewed develop tree")
    old = "1.3.0" if base == BOOTSTRAP else version(run("git", "show", f"{base}:{PROJECT}"))
    new = version(run("git", "show", f"{head}:{PROJECT}"))
    if base != BOOTSTRAP and preserves_version(base, head):
        if new != old:
            raise ValueError("Non-product batch must keep the existing version")
        return None
    return f"v{new}" if check_version(base, old, new) else None


def ensure_tag(tag, sha, create):
    if tag is None:
        print("Version unchanged. Preserve existing tags.")
        return
    existing = ref_sha(f"tags/{tag}")
    if existing and existing != sha:
        raise ValueError(f"{tag} already exists on a different commit")
    if not existing and create:
        api("git/refs", {"ref": f"refs/tags/{tag}", "sha": sha})
    print(tag, sha)


def finish(sha):
    parents = run("git", "show", "--no-show-signature", "-s", "--format=%P", sha).split()
    if len(parents) != 2:
        raise ValueError("Expected a merge commit")
    base, head = parents
    tag = verify(base, head, sha)
    print(f"Identical trees: main {sha}, reviewed develop {head}")
    try:
        ensure_tag(tag, sha, True)
    except (subprocess.CalledProcessError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Tag request failed. Re-run the Release workflow for {sha} to check or create {tag}") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    tasks = parser.add_subparsers(dest="task", required=True)
    prep = tasks.add_parser("prepare")
    prep.add_argument("part", choices=["patch", "minor", "major"], nargs="?", default="patch")
    prep.add_argument("--dry-run", action="store_true")
    task = tasks.add_parser("task")
    task.add_argument("event")
    check = tasks.add_parser("check")
    check.add_argument("base")
    check.add_argument("head")
    post = tasks.add_parser("finish")
    post.add_argument("sha")
    args = parser.parse_args()
    if args.task == "prepare":
        prepare(args.part, args.dry_run)
    elif args.task == "task":
        with open(args.event, encoding="utf-8") as event:
            pr = json.load(event)["pull_request"]
        check_task(pr["base"]["sha"], "HEAD", pr["title"], pr["body"] or "")
    elif args.task == "check":
        ensure_tag(verify(args.base, args.head, "HEAD"), args.head, False)
    else:
        finish(args.sha)
