import base64
import subprocess
import unittest
from unittest.mock import patch

import bump_versions as versions

REPO = "example/skills"
SKILL = "my-stack/SKILL.md"
OTHER_SKILL = "modern-python-syntax/SKILL.md"
SKILL_TEXT = "---\nname: example\nmetadata:\n  version: 1.2.3\n---\n\n# Example\n"
MANIFEST = '{\n  "name": "dev-skills",\n  "version": "2.3.4"\n}\n'
commit_response = {
    "data": {"createCommitOnBranch": {"commit": {"oid": "version-commit"}}}
}


def changed_file(path, *, status="modified", additions=2, deletions=0, **extra):
    return {
        "filename": path,
        "status": status,
        "additions": additions,
        "deletions": deletions,
        **extra,
    }


def git_fixture(*args):
    command, *params = args
    if command == "log":
        return ""
    if command == "ls-tree":
        return "100644 blob"
    if command == "show":
        return MANIFEST if params[0].endswith(versions.PLUGIN) else SKILL_TEXT
    raise AssertionError(args)


class BumpVersionsTests(unittest.TestCase):
    def test_patch_minor_and_major_update_two_skills_in_one_commit(self):
        for labels, skill, plugin in (
            ([], "1.2.4", "2.3.5"),
            (["bump:minor"], "1.3.0", "2.4.0"),
            (["bump:minor", "bump:major"], "2.0.0", "3.0.0"),
        ):
            with (
                self.subTest(labels=labels),
                patch.object(versions, "main_head", return_value="main-head"),
                patch.object(versions, "git", side_effect=git_fixture),
                patch.object(
                    versions,
                    "github",
                    side_effect=[
                        [[changed_file(SKILL), changed_file(OTHER_SKILL)]],
                        commit_response,
                    ],
                ) as github,
            ):
                pr = {
                    "number": 41,
                    "changed_files": 2,
                    "labels": [{"name": label} for label in labels],
                }
                versions.bump_for_pull_request(REPO, pr)
                self.assertEqual(github.call_count, 2)
                commit = github.call_args.kwargs["payload"]["variables"]["input"]
                self.assertEqual(commit["expectedHeadOid"], "main-head")
                self.assertEqual(commit["message"]["body"], "Version-Bump-PR: 41")
                actual = {
                    file["path"]: base64.b64decode(file["contents"]).decode()
                    for file in commit["fileChanges"]["additions"]
                }
                self.assertEqual(
                    actual,
                    {
                        versions.PLUGIN: MANIFEST.replace("2.3.4", plugin),
                        SKILL: SKILL_TEXT.replace("1.2.3", skill),
                        OTHER_SKILL: SKILL_TEXT.replace("1.2.3", skill),
                    },
                )

    def test_skip_docs_ci_and_version_only_changes(self):
        version_edit = changed_file(
            SKILL,
            additions=1,
            deletions=1,
            patch="@@ -3,3 +3,3 @@\n metadata:\n-  version: 1.2.2\n+  version: 1.2.3\n ---",
            sha="skill-blob",
        )
        files = [
            changed_file("AGENTS.md"),
            changed_file(".github/workflows/bump-versions.yml"),
            version_edit,
        ]
        blob = {"content": base64.b64encode(SKILL_TEXT.encode()).decode()}
        with (
            patch.object(versions, "github", side_effect=[[files], blob]) as github,
            patch.object(versions, "main_head") as main_head,
        ):
            versions.bump_for_pull_request(
                REPO, {"number": 42, "changed_files": 3, "labels": []}
            )
        self.assertEqual(github.call_count, 2)
        main_head.assert_not_called()

    def test_version_example_in_body_is_a_skill_change(self):
        example = changed_file(
            SKILL,
            additions=1,
            deletions=1,
            patch="@@ -8 +8 @@\n-  version: 1.2.2\n+  version: 1.2.3",
            sha="skill-blob",
        )
        blob = {
            "content": base64.b64encode(
                (SKILL_TEXT + "  version: 1.2.3\n").encode()
            ).decode()
        }
        with patch.object(versions, "github", return_value=blob):
            self.assertEqual(versions.changed_skills(REPO, [example]), (True, [SKILL]))

    def test_adding_and_removing_skills_only_bumps_plugin(self):
        changes = [
            changed_file(SKILL, status="added"),
            changed_file(OTHER_SKILL, status="removed"),
        ]
        self.assertEqual(versions.changed_skills(REPO, changes), (True, []))

    def test_rerun_skips_commit_already_on_main(self):
        with (
            patch.object(versions, "main_head", return_value="main-head"),
            patch.object(
                versions, "git", return_value="existing-version-commit"
            ) as git,
            patch.object(
                versions, "github", return_value=[[changed_file(SKILL)]]
            ) as github,
        ):
            versions.bump_for_pull_request(
                REPO, {"number": 44, "changed_files": 1, "labels": []}
            )
        self.assertIn("--grep=^Version-Bump-PR: 44$", git.call_args.args)
        github.assert_called_once()

    def test_head_race_recomputes_from_new_version(self):
        manifests = iter([MANIFEST, MANIFEST.replace("2.3.4", "2.3.5")])

        def git_after_merge(*args):
            if args[0] == "show" and args[1].endswith(versions.PLUGIN):
                return next(manifests)
            return git_fixture(*args)

        with (
            patch.object(
                versions, "main_head", side_effect=["old-head", "new-head", "new-head"]
            ),
            patch.object(versions, "git", side_effect=git_after_merge),
            patch.object(
                versions,
                "github",
                side_effect=[
                    [[changed_file(SKILL)]],
                    subprocess.CalledProcessError(1, "gh"),
                    commit_response,
                ],
            ) as github,
        ):
            versions.bump_for_pull_request(
                REPO, {"number": 45, "changed_files": 1, "labels": []}
            )
        first, second = [
            call.kwargs["payload"]["variables"]["input"]
            for call in github.call_args_list[1:]
        ]
        self.assertEqual(first["expectedHeadOid"], "old-head")
        self.assertEqual(second["expectedHeadOid"], "new-head")
        manifest = second["fileChanges"]["additions"][0]["contents"]
        self.assertEqual(
            base64.b64decode(manifest).decode(), MANIFEST.replace("2.3.4", "2.3.6")
        )
