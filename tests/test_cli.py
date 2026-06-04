import io
import unittest
from contextlib import redirect_stdout

from gcommit import __version__
from gcommit.cli import main


class CliTests(unittest.TestCase):
    def test_version_is_wrapper_version(self):
        output = io.StringIO()

        with redirect_stdout(output):
            result = main(["--version"])

        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue().strip(), f"gcommit {__version__}")

    def test_help_describes_public_commands(self):
        output = io.StringIO()

        with redirect_stdout(output):
            result = main(["--help"])

        self.assertEqual(result, 0)
        rendered = output.getvalue()
        self.assertIn("gcommit commit", rendered)
        self.assertIn("gcommit doctor", rendered)
        self.assertIn("small", rendered)
        self.assertIn("qwen2.5-coder:1.5b", rendered)
        self.assertIn("huge", rendered)
        self.assertIn("qwen2.5-coder:32b", rendered)


if __name__ == "__main__":
    unittest.main()
