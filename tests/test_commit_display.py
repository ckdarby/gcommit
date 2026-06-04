import io
import unittest
from contextlib import redirect_stdout

from gcommit.commit import print_generated_message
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
