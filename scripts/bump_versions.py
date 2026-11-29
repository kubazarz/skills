"""Bump skill versions for one merged pull request."""

import base64
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

PLUGIN = ".claude-plugin/plugin.json"
SKILL_PATH = re.compile(r"[a-z0-9][a-z0-9-]*/SKILL\.md")
SEMVER = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
VERSION_LINE = re.compile(
    rf"^  version:[ \t]*(?P<quote>['\"]?)(?P<version>{SEMVER})(?P=quote)"
    r"[ \t]*(?:#[^\r\n]*)?\r?$",
    re.MULTILINE,
)
COMMIT_MUTATION = """
mutation ($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { oid } }
}
"""


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args]).decode("utf-8")


def github(*args: str, payload: dict | None = None) -> Any:
    result = subprocess.check_output(
        ["gh", "api", *args],
        input=json.dumps(payload).encode() if payload is not None else None,
    )
    return json.loads(result)


def skill_version_span(content: str) -> tuple[int, int]:
    header = re.match(r"---\r?\n(.*?)^---[ \t]*\r?$", content, re.MULTILINE | re.DOTALL)
    if header is None:
        raise ValueError("Expected skill frontmatter")
    metadata = re.search(
        r"^metadata:[ \t]*(?:#[^\r\n]*)?\r?\n((?:[ \t][^\r\n]*\r?\n|\r?\n)*)",
        header[1],
        re.MULTILINE,
    )
    if metadata is None:
        raise ValueError("Expected a metadata block in skill frontmatter")
    matches = list(VERSION_LINE.finditer(metadata[1]))
    if len(matches) != 1:
        raise ValueError("Expected one metadata.version with a major.minor.patch value")
    offset = header.start(1) + metadata.start(1)
    start, end = matches[0].span("version")
    return offset + start, offset + end


def is_version_only(repo: str, change: dict) -> bool:
    if change["additions"] != 1 or change["deletions"] != 1:
        return False
    header, _, patch = change.get("patch", "").partition("\n")
    hunk = re.fullmatch(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@.*", header)
    lines = patch.splitlines()
    edits = [
        (index, line) for index, line in enumerate(lines) if line.startswith(("+", "-"))
    ]
    if (
        not hunk
        or len(edits) != 2
        or not all(VERSION_LINE.fullmatch(line[1:]) for _, line in edits)
    ):
        return False

    added_index = next(index for index, line in edits if line.startswith("+"))
    added_line = int(hunk[1]) + sum(
        line.startswith(" ") for line in lines[:added_index]
    )
    blob = github(f"repos/{repo}/git/blobs/{change['sha']}")
    content = base64.b64decode(blob["content"]).decode("utf-8")
    start, _ = skill_version_span(content)
    return added_line == content.count("\n", 0, start) + 1


def changed_skills(repo: str, changes: list[dict]) -> tuple[bool, list[str]]:
    plugin_changed = False
    skills = []
    for change in changes:
        path = change["filename"]
        is_skill = SKILL_PATH.fullmatch(path)
        if change["status"] == "renamed":
            plugin_changed |= bool(
                is_skill or SKILL_PATH.fullmatch(change["previous_filename"])
            )
        elif is_skill and not is_version_only(repo, change):
            plugin_changed = True
            if change["status"] not in {"added", "copied", "removed"}:
                skills.append(path)
    return plugin_changed, skills


def bumped(version: str, part: int) -> str:
    if not re.fullmatch(SEMVER, version):
        raise ValueError(f"Expected major.minor.patch, got {version!r}")
    numbers = [int(number) for number in version.split(".")]
    numbers[part] += 1
    numbers[part + 1 :] = [0] * (2 - part)
    return ".".join(map(str, numbers))


def updated_files(head: str, skills: list[str], part: int) -> dict[str, str]:
    manifest = git("show", f"{head}:{PLUGIN}")
    current = json.loads(manifest)["version"]
    field = re.search(r'(?m)^  "version":[ \t]*"(?P<version>[^"\r\n]+)"', manifest)
    if not field or field["version"] != current:
        raise ValueError(f"Cannot locate the version field in {PLUGIN}")
    start, end = field.span("version")
    updates = {PLUGIN: manifest[:start] + bumped(current, part) + manifest[end:]}
    for path in skills:
        if not git("ls-tree", head, "--", path):
            continue
        content = git("show", f"{head}:{path}")
        try:
            start, end = skill_version_span(content)
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
        updates[path] = (
            content[:start] + bumped(content[start:end], part) + content[end:]
        )
    return updates


def main_head() -> str:
    git("fetch", "--no-tags", "origin", "refs/heads/main")
    return git("rev-parse", "FETCH_HEAD").strip()


def bump_for_pull_request(repo: str, pull_request: dict) -> None:
    number = int(pull_request["number"])
    marker = f"Version-Bump-PR: {number}"
    labels = {label["name"] for label in pull_request["labels"]}
    part = next(
        (
            index
            for index, label in enumerate(("bump:major", "bump:minor"))
            if label in labels
        ),
        2,
    )
    pages = github(
        f"repos/{repo}/pulls/{number}/files?per_page=100", "--paginate", "--slurp"
    )
    changes = [change for page in pages for change in page]
    if len(changes) != pull_request["changed_files"]:
        raise ValueError(f"GitHub returned an incomplete file list for PR #{number}")
    plugin_changed, skills = changed_skills(repo, changes)
    if not plugin_changed:
        print(f"PR #{number} has no skill changes that require a version bump.")
        return

    for attempt in range(3):
        head = main_head()
        if git(
            "log", "--first-parent", "-1", "--format=%H", f"--grep=^{marker}$", head
        ):
            print(f"PR #{number} already has a version bump.")
            return
        files = updated_files(head, skills, part)
        try:
            result = github(
                "graphql",
                "--input",
                "-",
                payload={
                    "query": COMMIT_MUTATION,
                    "variables": {
                        "input": {
                            "branch": {
                                "repositoryNameWithOwner": repo,
                                "branchName": "main",
                            },
                            "expectedHeadOid": head,
                            "message": {
                                "headline": f"Bump versions for PR #{number}",
                                "body": marker,
                            },
                            "fileChanges": {
                                "additions": [
                                    {
                                        "path": path,
                                        "contents": base64.b64encode(
                                            text.encode()
                                        ).decode(),
                                    }
                                    for path, text in files.items()
                                ],
                            },
                        },
                    },
                },
            )
        except subprocess.CalledProcessError:
            if attempt == 2 or main_head() == head:
                raise
        else:
            commit = result["data"]["createCommitOnBranch"]["commit"]["oid"]
            print(f"Bumped versions for PR #{number}: {commit}")
            return


if __name__ == "__main__":
    event = json.loads(
        Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")
    )
    pull_request = event["pull_request"]
    if pull_request["merged"] and pull_request["base"]["ref"] == "main":
        bump_for_pull_request(os.environ["GITHUB_REPOSITORY"], pull_request)
