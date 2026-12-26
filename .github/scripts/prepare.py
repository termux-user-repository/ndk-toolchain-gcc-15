#!/usr/bin/env python3
"""Prepare step for GitHub Actions toolchain builds.

Resolves:
  - tree_sha: Git tree hash of HEAD (stable across PR merge / squash-merge when
    the code tree is unchanged).
  - release_tag: Release tag name on push to refs/tags/* or push to main with a
    `[tag:...]` marker in the commit message.
  - reuse_run_id: Existing successful build.yml run ID that already has all 4
    non-expired arch artifacts for tree_sha (skipped when `[rebuild]` is set).
"""

import json
import os
import re
import subprocess

ARCHES = ("aarch64", "arm", "i686", "x86_64")
WORKFLOW_PATH = ".github/workflows/build.yml"


def run_cmd(cmd: list[str]) -> str:
    return subprocess.check_output(cmd, text=True).strip()


def resolve_release_tag(event_name: str, ref: str, ref_name: str, commit_msg: str) -> str:
    if event_name != "push":
        return ""
    if ref.startswith("refs/tags/"):
        return ref_name
    if ref == "refs/heads/main":
        match = re.search(r"\[tag:\s*([A-Za-z0-9._-]+)\s*\]", commit_msg)
        if match:
            return match.group(1)
    return ""


def find_reusable_run(repo: str, tree_sha: str, current_run_id: str) -> str:
    arch_run_sets: list[set[int]] = []
    for arch in ARCHES:
        name = f"newer-toolchain-{arch}-{tree_sha}"
        out = run_cmd([
            "gh", "api",
            f"repos/{repo}/actions/artifacts?name={name}&per_page=100",
        ])
        data = json.loads(out)
        run_ids = {
            a["workflow_run"]["id"]
            for a in data.get("artifacts", [])
            if not a.get("expired", True) and a.get("workflow_run")
        }
        if not run_ids:
            return ""
        arch_run_sets.append(run_ids)

    common_runs = set.intersection(*arch_run_sets)
    for rid in sorted(common_runs, reverse=True):
        if str(rid) == current_run_id:
            continue
        run_info = json.loads(run_cmd([
            "gh", "api", f"repos/{repo}/actions/runs/{rid}",
        ]))
        if (
            run_info.get("status") == "completed"
            and run_info.get("conclusion") == "success"
            and run_info.get("path") == WORKFLOW_PATH
        ):
            return str(rid)
    return ""


def main() -> None:
    tree_sha = run_cmd(["git", "rev-parse", "HEAD^{tree}"])
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    ref = os.environ.get("GITHUB_REF", "")
    ref_name = os.environ.get("GITHUB_REF_NAME", "")
    commit_msg = os.environ.get("COMMIT_MSG", "")
    head_msg = run_cmd(["git", "log", "-1", "--pretty=%B"])
    repo = os.environ["GITHUB_REPOSITORY"]
    current_run_id = os.environ.get("GITHUB_RUN_ID", "")

    release_tag = resolve_release_tag(event_name, ref, ref_name, commit_msg)
    force_rebuild = ("[rebuild]" in commit_msg) or ("[rebuild]" in head_msg)
    reuse_run_id = "" if force_rebuild else find_reusable_run(repo, tree_sha, current_run_id)

    print(f"tree_sha={tree_sha}")
    print(f"release_tag={release_tag}")
    print(f"force_rebuild={force_rebuild}")
    print(f"reuse_run_id={reuse_run_id}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write(f"tree_sha={tree_sha}\n")
            f.write(f"release_tag={release_tag}\n")
            f.write(f"reuse_run_id={reuse_run_id}\n")


if __name__ == "__main__":
    main()
