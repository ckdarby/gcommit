import json
import unittest

from gcommit.diff import StagedSnapshot
from gcommit.review import (
    build_review_chunks,
    caveman_message,
    generate_auto_feedback,
    generate_commit_feedback,
    generate_fast_feedback,
    missing_covered_files,
    parse_json_object,
)


class ReviewTests(unittest.TestCase):
    def test_caveman_message_handles_docs_and_ci_without_model(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="A\t.github/workflows/ci.yml\nM\tREADME.md",
            numstat="1\t0\t.github/workflows/ci.yml\n2\t1\tREADME.md",
            stat="2 files changed",
            patch="",
        )

        message = caveman_message(snapshot)

        self.assertIsNotNone(message)
        self.assertEqual(message.subject, "Update docs and CI")
        self.assertEqual(message.files_covered, [".github/workflows/ci.yml", "README.md"])

    def test_auto_uses_caveman_path_without_model_call(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="M\tREADME.md",
            numstat="1\t1\tREADME.md",
            stat="1 file changed",
            patch="",
        )

        def fail_model(*_args, **_kwargs):
            raise AssertionError("model should not be called")

        message = generate_auto_feedback(snapshot, "model", "url", [], fail_model)

        self.assertEqual(message.subject, "Update README")

    def test_auto_uses_fast_path_after_rejection(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="M\tREADME.md",
            numstat="1\t1\tREADME.md",
            stat="1 file changed",
            patch="diff --git a/README.md b/README.md\n+++ b/README.md\n@@\n+docs",
        )

        def fake_model(_prompt, _model, _base_url, **_kwargs):
            return json.dumps(
                {
                    "subject": "Update README docs",
                    "body": "",
                    "summary": "Improves README docs.",
                    "risks": [],
                    "test_suggestions": [],
                    "confidence": "high",
                    "files_covered": ["README.md"],
                }
            )

        message = generate_auto_feedback(snapshot, "model", "url", ["Update README"], fake_model)

        self.assertEqual(message.subject, "Update README docs")

    def test_fast_feedback_uses_one_model_call_when_valid(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="M\tREADME.md\nM\tgcommit/commit.py",
            numstat="1\t1\tREADME.md\n3\t2\tgcommit/commit.py",
            stat="2 files changed",
            patch="diff --git a/README.md b/README.md\n+++ b/README.md\n@@\n+docs",
        )
        calls = {"count": 0}

        def fake_model(prompt, _model, _base_url, **_kwargs):
            calls["count"] += 1
            self.assertIn("Complete staged file inventory:", prompt)
            return json.dumps(
                {
                    "subject": "Update README and commit",
                    "body": "",
                    "summary": "Updates docs and commit flow.",
                    "risks": [],
                    "test_suggestions": [],
                    "confidence": "medium",
                    "files_covered": ["README.md", "gcommit/commit.py"],
                }
            )

        message = generate_fast_feedback(snapshot, "model", "url", [], fake_model)

        self.assertEqual(message.subject, "Update README and commit")
        self.assertEqual(calls["count"], 1)

    def test_build_review_chunks_includes_each_staged_file(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="A\t.github/workflows/ci.yml\nM\tREADME.md",
            numstat="1\t0\t.github/workflows/ci.yml\n2\t1\tREADME.md",
            stat="2 files changed",
            patch="\n".join(
                [
                    "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml",
                    "+++ b/.github/workflows/ci.yml",
                    "@@ -0,0 +1 @@",
                    "+name: CI",
                    "diff --git a/README.md b/README.md",
                    "--- a/README.md",
                    "+++ b/README.md",
                    "@@ -1 +1 @@",
                    "-old",
                    "+new",
                ]
            ),
        )

        chunks = build_review_chunks(snapshot)

        self.assertEqual([chunk.files for chunk in chunks], [[".github/workflows/ci.yml"], ["README.md"]])
        self.assertIn("name: CI", chunks[0].text)
        self.assertIn("+new", chunks[1].text)

    def test_generate_commit_feedback_retries_when_reduce_misses_a_file(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="A\t.github/workflows/ci.yml\nM\tREADME.md",
            numstat="1\t0\t.github/workflows/ci.yml\n2\t1\tREADME.md",
            stat="2 files changed",
            patch="diff --git a/README.md b/README.md\n+++ b/README.md\n@@\n+docs",
        )
        calls = {"reduce": 0}

        def fake_model(prompt, _model, _base_url, **kwargs):
            schema = kwargs.get("schema", {})
            required = schema.get("required", [])
            if "commit_terms" in required:
                return json.dumps(
                    {
                        "covered_files": prompt.split("Chunk files:\n", 1)[1].split("\n\n", 1)[0].splitlines(),
                        "summary": "Reviewed chunk",
                        "risks": [],
                        "missing_tests": [],
                        "commit_terms": ["docs", "CI"],
                    }
                )

            calls["reduce"] += 1
            if calls["reduce"] == 1:
                return json.dumps(
                    {
                        "subject": "Update GitHub workflow",
                        "body": "",
                        "summary": "Adds CI only",
                        "risks": [],
                        "test_suggestions": [],
                        "confidence": "medium",
                        "files_covered": [".github/workflows/ci.yml"],
                    }
                )
            return json.dumps(
                {
                    "subject": "Update docs and CI",
                    "body": "Document usage and add CI checks.",
                    "summary": "Updates docs and adds CI.",
                    "risks": ["CI may need repository permissions."],
                    "test_suggestions": ["Let GitHub Actions run."],
                    "confidence": "high",
                    "files_covered": [".github/workflows/ci.yml", "README.md"],
                }
            )

        message = generate_commit_feedback(snapshot, "model", "url", [], fake_model)

        self.assertEqual(message.subject, "Update docs and CI")
        self.assertEqual(message.body, "Document usage and add CI checks.")
        self.assertEqual(message.files_covered, [".github/workflows/ci.yml", "README.md"])
        self.assertEqual(calls["reduce"], 2)

    def test_generate_commit_feedback_falls_back_when_coverage_stays_invalid(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="A\t.github/workflows/ci.yml\nM\tREADME.md",
            numstat="1\t0\t.github/workflows/ci.yml\n2\t1\tREADME.md",
            stat="2 files changed",
            patch="diff --git a/README.md b/README.md\n+++ b/README.md\n@@\n+docs",
        )

        def fake_model(prompt, _model, _base_url, **kwargs):
            schema = kwargs.get("schema", {})
            required = schema.get("required", [])
            if "commit_terms" in required:
                return json.dumps(
                    {
                        "covered_files": prompt.split("Chunk files:\n", 1)[1].split("\n\n", 1)[0].splitlines(),
                        "summary": "Reviewed chunk",
                        "risks": [],
                        "missing_tests": [],
                        "commit_terms": ["docs", "CI"],
                    }
                )
            return json.dumps(
                {
                    "subject": "Update GitHub workflow",
                    "body": "",
                    "summary": "Adds CI only",
                    "risks": [],
                    "test_suggestions": [],
                    "confidence": "medium",
                    "files_covered": [".github/workflows/ci.yml"],
                }
            )

        message = generate_commit_feedback(snapshot, "model", "url", [], fake_model)

        self.assertEqual(message.subject, "Update docs and CI")
        self.assertTrue(message.used_fallback)
        self.assertEqual(message.files_covered, [".github/workflows/ci.yml", "README.md"])

    def test_generate_commit_feedback_falls_back_when_subject_is_empty(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="M\tREADME.md",
            numstat="1\t1\tREADME.md",
            stat="1 file changed",
            patch="diff --git a/README.md b/README.md\n+++ b/README.md\n@@\n+docs",
        )

        def fake_model(prompt, _model, _base_url, **kwargs):
            schema = kwargs.get("schema", {})
            required = schema.get("required", [])
            if "commit_terms" in required:
                return json.dumps(
                    {
                        "covered_files": ["README.md"],
                        "summary": "Reviewed docs.",
                        "risks": [],
                        "missing_tests": [],
                        "commit_terms": ["docs"],
                    }
                )
            return json.dumps(
                {
                    "subject": "",
                    "body": "",
                    "summary": "Reviewed docs.",
                    "risks": [],
                    "test_suggestions": [],
                    "confidence": "medium",
                    "files_covered": ["README.md"],
                }
            )

        message = generate_commit_feedback(snapshot, "model", "url", [], fake_model)

        self.assertEqual(message.subject, "Update README")
        self.assertTrue(message.used_fallback)
        self.assertIsNone(message.rejected_message)

    def test_generate_commit_feedback_preserves_grounding_failure_for_override(self):
        snapshot = StagedSnapshot(
            repo="/repo",
            name_status="M\tterraform/cloudops/cur.tf",
            numstat="3\t2\tterraform/cloudops/cur.tf",
            stat="1 file changed",
            patch="\n".join(
                [
                    "diff --git a/terraform/cloudops/cur.tf b/terraform/cloudops/cur.tf",
                    "+++ b/terraform/cloudops/cur.tf",
                    "@@",
                    "+INCLUDE_IAM_PRINCIPAL_DATA = true",
                    "+INCLUDE_RESOURCES = true",
                ]
            ),
        )

        def fake_model(prompt, _model, _base_url, **kwargs):
            schema = kwargs.get("schema", {})
            required = schema.get("required", [])
            if "commit_terms" in required:
                return json.dumps(
                    {
                        "covered_files": prompt.split("Chunk files:\n", 1)[1].split("\n\n", 1)[0].splitlines(),
                        "summary": "Reviewed CUR export settings.",
                        "risks": [],
                        "missing_tests": [],
                        "commit_terms": ["cur", "exports"],
                    }
                )
            return json.dumps(
                {
                    "subject": "Refactor `aws_bcmdataexports_export` resource",
                    "body": "Describe the CUR export attribute changes.",
                    "summary": "Updates CUR export settings.",
                    "risks": [],
                    "test_suggestions": [],
                    "confidence": "high",
                    "files_covered": ["terraform/cloudops/cur.tf"],
                }
            )

        message = generate_commit_feedback(snapshot, "model", "url", [], fake_model)

        self.assertEqual(message.subject, "Update cur")
        self.assertTrue(message.used_fallback)
        self.assertIn("not grounded", message.fallback_reason)
        self.assertIsNotNone(message.rejected_message)
        self.assertEqual(message.rejected_message.subject, "Refactor `aws_bcmdataexports_export` resource")
        self.assertEqual(message.rejected_message.body, "Describe the CUR export attribute changes.")

    def test_missing_covered_files_normalizes_dot_prefixes(self):
        self.assertEqual(missing_covered_files(["README.md"], ["./README.md"]), [])

    def test_parse_json_object_accepts_fenced_json(self):
        self.assertEqual(parse_json_object('```json\n{"ok": true}\n```'), {"ok": True})


if __name__ == "__main__":
    unittest.main()
