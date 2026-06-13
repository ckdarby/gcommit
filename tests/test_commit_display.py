import io
import unittest
from contextlib import redirect_stdout

from gcommit.commit import commit_prompt, print_generated_message
from gcommit.subject import GeneratedMessage


class CommitDisplayTests(unittest.TestCase):
    def test_prints_full_model_text_and_fallback_subject(self):
        message = GeneratedMessage(
            subject="Update docs and CI",
            model_text="Update GitHub workflow with a deliberately long untruncated line\n\nBody detail",
            used_fallback=True,
        )
        output = io.StringIO()

        with redirect_stdout(output):
            print_generated_message(message)

        rendered = output.getvalue()
        self.assertIn("Update GitHub workflow with a deliberately long untruncated line", rendered)
        self.assertIn("Body detail", rendered)
        self.assertIn("Using fallback subject:", rendered)
        self.assertIn("Update docs and CI", rendered)

    def test_prints_rejected_ai_subject_when_fallback_can_be_overridden(self):
        message = GeneratedMessage(
            subject="Update cur",
            model_text='{"subject": "Refactor `aws_bcmdataexports_export` resource"}',
            used_fallback=True,
            fallback_reason="Previous subject was not grounded in every staged change",
            rejected_message=GeneratedMessage(
                subject="Refactor `aws_bcmdataexports_export` resource",
                body="Describe the CUR export attribute changes.",
                model_text='{"subject": "Refactor `aws_bcmdataexports_export` resource"}',
            ),
        )
        output = io.StringIO()

        with redirect_stdout(output):
            print_generated_message(message)

        rendered = output.getvalue()
        self.assertIn("Fallback reason:", rendered)
        self.assertIn("Using fallback subject:", rendered)
        self.assertIn("Rejected AI subject:", rendered)
        self.assertIn("Refactor `aws_bcmdataexports_export` resource", rendered)
        self.assertIn("Rejected AI body:", rendered)
        self.assertIn("Describe the CUR export attribute changes.", rendered)
        self.assertEqual(commit_prompt(message), "Commit fallback subject? [y/N/e/r/u=use AI anyway] ")

    def test_prints_deterministic_subject_without_model_section(self):
        message = GeneratedMessage(subject="Update README", model_text="", used_fallback=True)
        output = io.StringIO()

        with redirect_stdout(output):
            print_generated_message(message)

        rendered = output.getvalue()
        self.assertIn("Deterministic subject:", rendered)
        self.assertNotIn("Model output:", rendered)


if __name__ == "__main__":
    unittest.main()
