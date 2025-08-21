#!/usr/bin/env python3
"""
Archive non-archived GitHub repositories (safe-by-default).

What it does
------------
- Lists all repositories YOU own (personal account).
- Skips any that are already archived.
- Skips anything you list in EXCLUDE_REPOS.
- DRY_RUN=True by default: prints what it *would* archive.
- When you're ready, set DRY_RUN=False.

Optionally:
- You can include specific organizations by adding their names to INCLUDE_ORGS.
  (Be careful: org repos affect everyone. Leave empty unless you intend this.)

Setup
-----
1) pip install requests
2) Export a GitHub token with repo scope:
   export GITHUB_TOKEN=ghp_************************************
3) (Optional) Set your username if needed:
   export GITHUB_USERNAME=your-username

Then run:
   python archive_repos.py

Edit EXCLUDE_REPOS below to protect any repos from archiving.
"""

import os
import sys
import time
import requests
from typing import Iterable, List, Dict

API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

# -------------------- CONFIGURE THESE --------------------

# Safety first: preview actions without changing anything.
DRY_RUN = True  # Change to False when you're ready.

# Repos to *never* archive (edit this before running for real).
# Use full name format: "owner/repo"
EXCLUDE_REPOS = {
    # Examples:
    # "yourname/dotfiles",
    # "yourname/important-project",
}

# Include organization repos? List org names explicitly if you intend to.
INCLUDE_ORGS: List[str] = [
    # "my-org",
]

# Optional: filter by visibility
ONLY_PUBLIC = False     # archive only public repos if True
ONLY_PRIVATE = False    # archive only private repos if True

# --------------------------------------------------------


def gh(token: str, method: str, path: str, **kwargs) -> requests.Response:
    url = f"{API}{path}"
    hdrs = {**HEADERS, "Authorization": f"Bearer {token}"}
    return requests.request(method, url, headers=hdrs, **kwargs)


def paged(token: str, method: str, path: str, params=None) -> Iterable[Dict]:
    """Iterate over a GitHub collection endpoint handling pagination."""
    if params is None:
        params = {}
    params = dict(params)
    params.setdefault("per_page", 100)
    page = 1
    while True:
        params["page"] = page
        resp = gh(token, method, path, params=params)
        if resp.status_code != 200:
            raise RuntimeError(f"{method} {path} failed ({resp.status_code}): {resp.text}")
        items = resp.json()
        if not items:
            break
        for it in items:
            yield it
        page += 1


def get_username(token: str) -> str:
    # Prefer env override
    env_user = os.getenv("GITHUB_USERNAME")
    if env_user:
        return env_user

    resp = gh(token, "GET", "/user")
    if resp.status_code != 200:
        raise RuntimeError(f"GET /user failed ({resp.status_code}): {resp.text}")
    return resp.json()["login"]


def list_user_owned_repos(token: str) -> List[Dict]:
    # affiliation=owner returns repos you personally own (not orgs)
    repos = list(paged(token, "GET", "/user/repos", params={"affiliation": "owner"}))
    return repos


def list_org_repos(token: str, org: str) -> List[Dict]:
    return list(paged(token, "GET", f"/orgs/{org}/repos", params={"type": "all"}))


def should_consider(repo: Dict) -> bool:
    if repo.get("archived"):
        return False
    if f'{repo["owner"]["login"]}/{repo["name"]}' in EXCLUDE_REPOS:
        return False
    if ONLY_PUBLIC and repo.get("private"):
        return False
    if ONLY_PRIVATE and not repo.get("private"):
        return False
    return True


def archive_repo(token: str, full_name: str) -> None:
    if DRY_RUN:
        print(f"[DRY-RUN] Would archive: {full_name}")
        return
    resp = gh(token, "PATCH", f"/repos/{full_name}", json={"archived": True})
    if resp.status_code not in (200):
        raise RuntimeError(f"PATCH /repos/{full_name} failed ({resp.status_code}): {resp.text}")
    print(f"[OK] Archived: {full_name}")


def main():
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        print("Error: GITHUB_TOKEN is not set. Export a token with 'repo' scope.", file=sys.stderr)
        sys.exit(1)

    username = get_username(token)
    print(f"Authenticated as: {username}")
    print(f"DRY_RUN = {DRY_RUN}")
    if EXCLUDE_REPOS:
        print(f"Excluding {len(EXCLUDE_REPOS)} repos (edit EXCLUDE_REPOS to change)")

    # Collect repos
    candidates: List[Dict] = []
    # Personal
    for r in list_user_owned_repos(token):
        candidates.append(r)
    # Orgs (explicit)
    for org in INCLUDE_ORGS:
        try:
            org_repos = list_org_repos(token, org)
            candidates.extend(org_repos)
        except Exception as e:
            print(f"Warning: failed to list org '{org}': {e}", file=sys.stderr)

    # De-duplicate by full name
    by_full: Dict[str, Dict] = {f'{r["owner"]["login"]}/{r["name"]}': r for r in candidates}

    # Filter
    todo = [r for r in by_full.values() if should_consider(r)]
    todo_sorted = sorted(todo, key=lambda r: r["full_name"].lower())

    if not todo_sorted:
        print("Nothing to do: no eligible repositories found (already archived or excluded).")
        return

    print(f"Found {len(todo_sorted)} repos to archive:")
    for r in todo_sorted:
        print("  -", r["full_name"])

    # Final safety pause on real run
    if not DRY_RUN:
        print("\nArchiving… (Ctrl+C to abort)")
        time.sleep(2)

    # Execute
    for r in todo_sorted:
        archive_repo(token, r["full_name"])

    print("\nDone." if not DRY_RUN else "\nDry run complete. Set DRY_RUN=False when ready.")


if __name__ == "__main__":
    main()
