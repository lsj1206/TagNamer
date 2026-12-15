"""Gate task PRs and high-impact integrations on Codex's latest review."""
from enum import Enum
import json
import os
import re
import subprocess
import time

from release import PROJECT, VERSION, run, version


def needs_review(target, files, tasks, force):
    if target != "main" or force or tasks > 1:
        return True
    critical = (".github/workflows/", "tools/", "src/Services/", "src/Models/",
                "src/ViewModels/", "src/Views/", "src/App.xaml.cs")
    return any(path == PROJECT or path.startswith(critical) for path in files)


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


def integration_changes(base, head):
    files = set()
    tasks = 0
    log = subprocess.check_output(["git", "log", "--first-parent", "-z", "--format=%H%x00%s",
                                   f"{base}..{head}"]).split(b"\0")
    for sha, subject in zip(log[::2], log[1::2]):
        commit = sha.decode()
        diff = subprocess.check_output(["git", "diff", "--raw", "-z", "--no-renames", "--no-abbrev",
                                        commit + "^1", commit, "--"]).split(b"\0")
        paths = [path.decode(errors="surrogateescape") for path in diff[1::2]]
        if paths == [PROJECT] and version_only(subject.decode(errors="replace"), diff[0]):
            continue
        files.update(paths)
        tasks += 1
    return files, tasks


class Review(Enum):
    COMPLETE = "Codex review complete."
    MISSING = "No Codex summary. Request @codex review and re-run after completion."
    STALE = "Only other commits reviewed. Request @codex review for this head and re-run."
    RUNNING = "Review in progress. Wait for completion and re-run."
    FINDINGS = "Resolve findings, confirm a clean review and re-run."
    MALFORMED = "Invalid Codex summary. Check the bot format, update parser and tests if needed, then re-run."
    API_ERROR = "Cannot read GitHub comments. Check API access and rate limits, then re-run."


def summary_state(body, head):
    if "codex-review-state" not in body and "codex-pull-request-review-summary" not in body:
        return Review.MISSING
    match = re.search(r"<!-- codex-review-state:v1 (.+?) -->", body)
    if not match or body.count("codex-review-state") != 1:
        return Review.MALFORMED
    try:
        summary = json.loads(match[1])["code_review"]
        sha = summary["commit_sha"]
        if not isinstance(sha, str) or not sha.strip():
            return Review.MALFORMED
        if sha != head:
            return Review.STALE
        if summary["status"] in ("running", "in_progress", "queued", "pending"):
            return Review.RUNNING
        if summary["status"] == "completed" and isinstance(summary["has_unresolved_findings"], bool):
            return Review.FINDINGS if summary["has_unresolved_findings"] else Review.COMPLETE
    except (ValueError, TypeError, KeyError):
        return Review.MALFORMED
    return Review.MALFORMED


def review_state(comments, head):
    latest = None
    result = Review.MISSING
    for comment in comments:
        if (comment.get("user") or {}).get("id") != 199175422:
            continue
        state = summary_state(comment["body"], head)
        if state == Review.MISSING:
            continue
        if state == Review.STALE:
            if latest is None:
                result = state
            continue
        stamp = (comment["updated_at"], comment["id"])
        if latest is None or stamp > latest:
            latest, result = stamp, state
    return result


def poll(url, head):
    try:
        pages = json.loads(run("gh", "api", "--paginate", "--slurp", url))
        if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
            return Review.API_ERROR
        return review_state((c for page in pages for c in page), head)
    except (OSError, subprocess.CalledProcessError, ValueError, TypeError, KeyError, AttributeError):
        return Review.API_ERROR


def main():
    head = os.environ["HEAD"]
    target = os.environ["GITHUB_BASE_REF"]
    force = os.environ.get("FORCE_REVIEW") == "true"
    if target == "main" and not force:
        files, tasks = integration_changes(os.environ["BASE"], head)
        if not needs_review(target, files, tasks, force):
            print("Single low-risk integration: no additional review required")
            return
    url = f"repos/{os.environ['GITHUB_REPOSITORY']}/issues/{os.environ['PR']}/comments?per_page=100"
    previous = None
    for attempt in range(30):
        state = poll(url, head)
        if state != previous:
            print(head, state.name, state.value, flush=True)
            previous = state
        if state == Review.COMPLETE:
            return
        if attempt < 29:
            time.sleep(20)
    raise SystemExit(f"{head} {state.name}: {state.value}")


if __name__ == "__main__":
    main()
