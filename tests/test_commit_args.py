import unittest

from gcommit.commit import branch_name_from_subject, parse_commit_args


class BranchNameTests(unittest.TestCase):
    def test_derives_branch_from_conventional_subject(self):
        self.assertEqual(branch_name_from_subject("feat(auth): add login flow"), "feat/add-login-flow")

    def test_drops_scope_and_slugifies_description(self):
        self.assertEqual(branch_name_from_subject("fix: handle null pointer in parser"), "fix/handle-null-pointer-in-parser")

    def test_truncates_long_descriptions(self):
        name = branch_name_from_subject("feat: add one two three four five six seven eight")
        self.assertEqual(name, "feat/add-one-two-three-four-five")

    def test_non_conventional_subject_uses_change_prefix(self):
        self.assertEqual(branch_name_from_subject("Random subject here"), "change/random-subject-here")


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

    def test_branch_flag_sets_branch_without_consuming_a_value(self):
        options = parse_commit_args(["--branch", "--yes"])

        self.assertIsNotNone(options)
        self.assertTrue(options.branch)
        self.assertTrue(options.yes)
        self.assertEqual(options.git_args, [])

    def test_branch_defaults_to_false(self):
        options = parse_commit_args(["--fast"])

        self.assertIsNotNone(options)
        self.assertFalse(options.branch)

    def test_delegates_when_message_is_supplied(self):
        self.assertIsNone(parse_commit_args(["-m", "manual message"]))


if __name__ == "__main__":
    unittest.main()
