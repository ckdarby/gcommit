import unittest

from gcommit.diff import build_status_hint, parse_name_status
from gcommit.subject import fallback_subject, generate_message, generate_subject, sanitize_subject, subject_is_grounded


class SubjectTests(unittest.TestCase):
    def test_parse_name_status_handles_renames(self):
        self.assertEqual(parse_name_status("R100\told.py\tnew.py"), [("R100", ["old.py", "new.py"])])
        self.assertEqual(
            build_status_hint("R100\told.py\tnew.py"),
            "AUTHORITATIVE FILE STATUS (all staged files):\nrenamed: new.py",
        )

    def test_fallback_names_single_added_file(self):
        self.assertEqual(fallback_subject("A\tREADME.md", ""), "Add README")

    def test_fallback_names_gcommit_import_without_game_bias(self):
        name_status = "\n".join(
            [
                "A\tREADME.md",
                "A\tg",
                "A\tgcommit/subject.py",
                "A\ttests/test_subject.py",
            ]
        )
        patch = '\n+        "basic_ore",\n+        "gears",\n+        "orb_",'

        self.assertEqual(fallback_subject(name_status, patch), "Add gcommit")

    def test_fallback_accounts_for_root_files_and_workflows(self):
        name_status = "\n".join(["A\t.github/workflows/ci.yml", "M\tREADME.md"])

        self.assertEqual(fallback_subject(name_status, ""), "Update docs and CI")

    def test_grounding_rejects_subject_that_only_covers_one_changed_area(self):
        name_status = "\n".join(["A\t.github/workflows/ci.yml", "M\tREADME.md"])

        self.assertFalse(subject_is_grounded("Update GitHub workflow", name_status, "README workflow", "Update docs and CI"))
        self.assertTrue(subject_is_grounded("Update docs and CI", name_status, "README workflow", "Update docs and CI"))

    def test_ungrounded_model_subject_uses_gcommit_fallback(self):
        name_status = "\n".join(["A\tREADME.md", "A\tg", "A\tgcommit/subject.py"])

        subject = generate_subject(
            "change packet",
            name_status,
            "diff text",
            "unused-model",
            "unused-url",
            [],
            lambda _prompt, _model, _url: "Tune game balance",
        )

        self.assertEqual(subject, "Add gcommit")

    def test_generate_message_preserves_raw_model_text_when_using_fallback(self):
        name_status = "\n".join(["A\t.github/workflows/ci.yml", "M\tREADME.md"])

        message = generate_message(
            "change packet",
            name_status,
            "README workflow",
            "unused-model",
            "unused-url",
            [],
            lambda _prompt, _model, _url: "Update GitHub workflow\n\nExtra detail from the model",
        )

        self.assertEqual(message.subject, "Update docs and CI")
        self.assertEqual(message.model_text, "Update GitHub workflow\n\nExtra detail from the model")
        self.assertTrue(message.used_fallback)

    def test_sanitize_removes_model_prefixes(self):
        self.assertEqual(sanitize_subject("Subject: Add README.\nextra"), "Add README")

    def test_sanitize_does_not_truncate_long_subjects(self):
        subject = "Update documentation and continuous integration workflow setup with detailed wording"

        self.assertEqual(sanitize_subject(subject), subject)

    def test_grounding_rejects_branch_or_repo_subjects(self):
        self.assertFalse(subject_is_grounded("Update repo", "M\tREADME.md", "README", "Update README"))

    def test_grounding_accepts_conventional_commits_prefix(self):
        name_status = "\n".join(["A\t.github/workflows/ci.yml", "M\tREADME.md"])

        self.assertTrue(
            subject_is_grounded("docs: update docs and CI", name_status, "README workflow", "Update docs and CI")
        )
        self.assertTrue(subject_is_grounded("feat(readme): document setup", "M\tREADME.md", "README setup", "Update README"))

    def test_grounding_still_rejects_stray_mid_subject_colon(self):
        self.assertFalse(subject_is_grounded("Update docs: extra detail", "M\tREADME.md", "README", "Update README"))


if __name__ == "__main__":
    unittest.main()
