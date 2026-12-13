"""Gate task PRs and high-impact integrations on Codex's latest review."""
import json
import os
import re
import time

from release import run


def needs_review(target, files, tasks, force):
    if target != "main" or force or tasks > 1:
        return True
    critical = (".github/workflows/", "tools/", "src/Services/", "src/Models/",
                "src/ViewModels/", "src/App.xaml.cs")
    return any(path.startswith(critical) for path in files)


def complete(comments, head):
    # Codex currently publishes a structured summary. Fail closed on format changes.
    latest = None
    for comment in comments:
        if comment["user"]["id"] != 199175422:
            continue
        match = re.search(r"<!-- codex-review-state:v1 (.+?) -->", comment["body"])
        if match:
            review = json.loads(match[1])["code_review"]
            if review.get("commit_sha") != head:
                continue
            stamp = (comment["updated_at"], comment["id"])
            if latest is None or stamp > latest[0]:
                latest = (stamp, review)
    if latest is None:
        return False
    summary = latest[1]
    return summary.get("status") == "completed" and summary.get("has_unresolved_findings") is False


def main():
    head = os.environ["HEAD"]
    target = os.environ["GITHUB_BASE_REF"]
    span = f"{os.environ['BASE']}..{head}"
    files = run("git", "diff", "--name-only", span).splitlines()
    # A version-only preparation PR is not a separate feature.
    commits = run("git", "log", "--first-parent", "--format=%s", span).splitlines()
    tasks = sum(not re.fullmatch(r"release: v\d+\.\d+\.\d+(?: \(#\d+\))?", c) for c in commits)
    if not needs_review(target, files, tasks, os.environ.get("FORCE_REVIEW") == "true"):
        print("Single low-risk integration: no additional review required")
        return
    url = f"repos/{os.environ['GITHUB_REPOSITORY']}/issues/{os.environ['PR']}/comments?per_page=100"
    for attempt in range(30):
        pages = json.loads(run("gh", "api", "--paginate", "--slurp", url))
        if complete((c for page in pages for c in page), head):
            print("Codex review complete:", head)
            return
        if attempt < 29:
            time.sleep(20)
    raise SystemExit("No resolved Codex review for this SHA. Request @codex review, resolve findings and re-run.")


if __name__ == "__main__":
    main()
