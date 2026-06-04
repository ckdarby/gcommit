import unittest

from gcommit.commit import parse_commit_args


class ParseCommitArgsTests(unittest.TestCase):
    def test_accepts_wrapper_options_and_safe_git_flags(self):
        options = parse_commit_args(
            [
                "--print",
                "--review",
                "--model",
                "llama3",
                "--ollama-url=http://localhost:11434",
                "--author",
                "A User <a@example.com>",
                "--no-verify",
            ]
        )

        self.assertIsNotNone(options)
        self.assertTrue(options.print_only)
        self.assertEqual(options.mode, "review")
        self.assertEqual(options.model, "llama3")
        self.assertEqual(options.ollama_url, "http://localhost:11434")
        self.assertEqual(options.git_args, ["--author", "A User <a@example.com>", "--no-verify"])

    def test_accepts_mode_option(self):
        options = parse_commit_args(["--mode=fast"])

        self.assertIsNotNone(options)
        self.assertEqual(options.mode, "fast")

    def test_accepts_model_presets(self):
        options = parse_commit_args(["--model", "large"])

        self.assertIsNotNone(options)
        self.assertEqual(options.model, "qwen2.5-coder:7b")

    def test_accepts_exact_model_tags(self):
        options = parse_commit_args(["--model=qwen2.5-coder:14b"])

        self.assertIsNotNone(options)
        self.assertEqual(options.model, "qwen2.5-coder:14b")

    def test_delegates_when_message_is_supplied(self):
        self.assertIsNone(parse_commit_args(["-m", "manual message"]))


if __name__ == "__main__":
    unittest.main()
