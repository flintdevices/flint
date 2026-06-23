#!/usr/bin/env python3
"""Publish flint to the CardputerZero packages registry.

Usage (called by GitHub Actions — one step per subcommand):
  python3 scripts/publish-registry.py push
  python3 scripts/publish-registry.py close-stale
  python3 scripts/publish-registry.py open-pr

Required environment variables (all subcommands):
  GH_TOKEN          Classic PAT with write access to PACKAGES_FORK
  TAG_NAME          Release tag  (e.g. v1.2.3)
  VERSION           Debian version without leading 'v'  (e.g. 1.2.3)

Additional variables for 'push':
  DEB_FILE          Path to the arm64 .deb relative to GITHUB_WORKSPACE
  GITHUB_WORKSPACE  Root of the source checkout

Additional variables for 'open-pr':
  GH_PR_TOKEN       Classic PAT with repo scope on PACKAGES_UPSTREAM
                    (falls back to GH_TOKEN if not set)

Constants (hard-coded):
  PACKAGES_FORK     flintdevices/cardputer-zero-packages
  PACKAGES_UPSTREAM CardputerZero/packages
  PKG_NAME          flint
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PACKAGES_FORK = "flintdevices/cardputer-zero-packages"
PACKAGES_UPSTREAM = "CardputerZero/packages"
PKG_NAME = "flint"
BRANCH_FILE = Path(tempfile.gettempdir()) / "flint-publish-branch.txt"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(*cmd, cwd=None, capture=False):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, file=sys.stderr)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        raise subprocess.CalledProcessError(result.returncode, cmd)
    return result.stdout.strip() if capture else None


def github_api(method, path, token, payload=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "flint-publisher",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        f"https://api.github.com{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            message = json.loads(body).get("message", body)
        except json.JSONDecodeError:
            message = body
        raise RuntimeError(
            f"GitHub API {method} {path} -> HTTP {exc.code}: {message}"
        ) from exc


def repo_api(repo):
    return f"/repos/{urllib.parse.quote(repo, safe='/')}"


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_push():
    token = os.environ["GH_TOKEN"]
    version = os.environ["VERSION"]
    workspace = Path(os.environ["GITHUB_WORKSPACE"])
    deb_src = workspace / os.environ["DEB_FILE"]

    run("git", "config", "--global", "user.name", "github-actions[bot]")
    run("git", "config", "--global", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    run("git", "lfs", "install")

    workdir = Path(tempfile.mkdtemp(prefix="flint-registry-"))
    packages_dir = workdir / "packages"

    run("git", "clone", f"https://x-access-token:{token}@github.com/{PACKAGES_FORK}.git", str(packages_dir))
    run("git", "lfs", "install", cwd=packages_dir)
    run("git", "remote", "add", "upstream", f"https://github.com/{PACKAGES_UPSTREAM}.git", cwd=packages_dir)
    run("git", "fetch", "upstream", "main", cwd=packages_dir)
    run("git", "reset", "--hard", "upstream/main", cwd=packages_dir)

    branch = f"publish/{PKG_NAME}-{version}"
    run("git", "checkout", "-b", branch, cwd=packages_dir)

    app_dir = packages_dir / "pool" / "main" / PKG_NAME
    screenshots_dst = app_dir / "screenshots"
    screenshots_dst.mkdir(parents=True, exist_ok=True)

    for old_deb in app_dir.glob("*.deb"):
        old_deb.unlink()

    shutil.copy2(deb_src, app_dir)
    shutil.copy2(workspace / "share" / "images" / "flint.png", app_dir / "flint.png")

    for png in sorted((workspace / "docs" / "screenshots" / "1x").glob("*.png")):
        shutil.copy2(png, screenshots_dst / png.name)

    shutil.copy2(workspace / "packaging" / "registry-meta.json", app_dir / "meta.json")

    gitattributes = packages_dir / ".gitattributes"
    lfs_rule = "*.deb filter=lfs diff=lfs merge=lfs -text"
    existing = gitattributes.read_text(encoding="utf-8") if gitattributes.exists() else ""
    if lfs_rule not in existing:
        with gitattributes.open("a", encoding="utf-8") as fh:
            fh.write(f"{lfs_rule}\n")
        run("git", "add", ".gitattributes", cwd=packages_dir)

    run("git", "add", str(Path("pool") / "main" / PKG_NAME), cwd=packages_dir)
    run("git", "commit", "-m", f"publish: {PKG_NAME} {version}", cwd=packages_dir)
    run("git", "push", f"https://x-access-token:{token}@github.com/{PACKAGES_FORK}.git", branch, cwd=packages_dir)

    BRANCH_FILE.write_text(branch, encoding="utf-8")
    print(f"::notice title=Branch pushed::{PACKAGES_FORK}@{branch}")


def cmd_close_stale():
    token = os.environ["GH_TOKEN"]
    pr_token = os.environ.get("GH_PR_TOKEN") or token
    version = os.environ["VERSION"]
    fork_owner = PACKAGES_FORK.split("/")[0]

    try:
        pulls = github_api("GET", f"{repo_api(PACKAGES_UPSTREAM)}/pulls?state=open&per_page=100", pr_token)
    except RuntimeError as exc:
        print(f"::warning::Could not list open PRs: {exc}", file=sys.stderr)
        return

    for pr in pulls:
        head = pr.get("head", {})
        head_owner = head.get("user", {}).get("login", "")
        head_ref = head.get("ref", "")
        if head_owner != fork_owner:
            continue
        if not head_ref.startswith(f"publish/{PKG_NAME}-"):
            continue
        if head_ref == f"publish/{PKG_NAME}-{version}":
            continue
        pr_num = pr["number"]
        try:
            github_api("PATCH", f"{repo_api(PACKAGES_UPSTREAM)}/pulls/{pr_num}", pr_token, {"state": "closed"})
            github_api(
                "POST",
                f"{repo_api(PACKAGES_UPSTREAM)}/issues/{pr_num}/comments",
                pr_token,
                {"body": f"Superseded by version {version} — closing automatically."},
            )
            print(f"Closed stale PR #{pr_num} ({head_ref})")
        except RuntimeError as exc:
            print(f"::warning::Could not close stale PR #{pr_num}: {exc}", file=sys.stderr)


def cmd_open_pr():
    pr_token = os.environ.get("GH_PR_TOKEN") or os.environ["GH_TOKEN"]
    tag_name = os.environ["TAG_NAME"]
    version = os.environ["VERSION"]
    fork_owner = PACKAGES_FORK.split("/")[0]

    branch = BRANCH_FILE.read_text(encoding="utf-8").strip() if BRANCH_FILE.exists() else f"publish/{PKG_NAME}-{version}"

    pr_body = (
        f"Automated release of `{PKG_NAME}` version `{version}` "
        f"from [flint](https://github.com/{PACKAGES_FORK.split('/')[0]}/flint/releases/tag/{tag_name}).\n\n"
        f"Offensive security firmware for the M5Stack CardputerZero.\n\n"
        f"Website: https://flintdevices.dev"
    )

    try:
        pr = github_api(
            "POST",
            f"{repo_api(PACKAGES_UPSTREAM)}/pulls",
            pr_token,
            {
                "title": f"publish: {PKG_NAME} {version}",
                "head": f"{fork_owner}:{branch}",
                "base": "main",
                "body": pr_body,
                "maintainer_can_modify": True,
            },
        )
        pr_url = pr["html_url"]
        print(f"::notice title=Registry PR::{pr_url}")
    except RuntimeError as exc:
        branch_ref = urllib.parse.quote(f"{fork_owner}:{branch}", safe=":")
        fallback = f"https://github.com/{PACKAGES_UPSTREAM}/compare/main...{branch_ref}?expand=1"
        print(f"::warning::Could not create PR automatically: {exc}", file=sys.stderr)
        print(f"::warning::Open PR manually: {fallback}", file=sys.stderr)
        print(f"::notice title=Registry PR (manual)::{fallback}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

SUBCOMMANDS = {"push": cmd_push, "close-stale": cmd_close_stale, "open-pr": cmd_open_pr}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SUBCOMMANDS:
        print(f"Usage: {sys.argv[0]} <{'|'.join(SUBCOMMANDS)}>", file=sys.stderr)
        sys.exit(1)
    if not os.environ.get("GH_TOKEN"):
        print("::error::GH_TOKEN is not set.", file=sys.stderr)
        sys.exit(1)
    SUBCOMMANDS[sys.argv[1]]()
