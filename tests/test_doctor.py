import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from gcommit.doctor import doctor, model_is_available, model_names_from_tags


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc, _traceback):
        return False

    def read(self, _size=-1):
        return json.dumps({"models": [{"name": "qwen2.5-coder:1.5b"}]}).encode("utf-8")


class DoctorTests(unittest.TestCase):
    def test_model_names_from_tags_reads_name_and_model_fields(self):
        self.assertEqual(
            model_names_from_tags({"models": [{"name": "one"}, {"model": "two"}]}),
            ["one", "two"],
        )

    def test_model_is_available_accepts_exact_match(self):
        self.assertTrue(model_is_available("qwen2.5-coder:1.5b", ["qwen2.5-coder:1.5b"]))

    def test_doctor_passes_when_dependencies_are_available(self):
        output = io.StringIO()

        def fake_which(command):
            return {
                "git": "/usr/bin/git",
                "ollama": "/usr/bin/ollama",
                "gcommit": "/home/user/.local/bin/gcommit",
            }.get(command)

        def fake_run(args, **_kwargs):
            return subprocess.CompletedProcess(args, 0, stdout="git version 2.45.0\n", stderr="")

        with patch("gcommit.doctor.shutil.which", side_effect=fake_which):
            with patch("gcommit.doctor.subprocess.run", side_effect=fake_run):
                with patch("gcommit.doctor.urllib.request.urlopen", return_value=FakeResponse()):
                    with redirect_stdout(output):
                        result = doctor([])

        self.assertEqual(result, 0)
        self.assertIn("Ready to use.", output.getvalue())

    def test_doctor_accepts_model_presets(self):
        output = io.StringIO()

        with patch("gcommit.doctor.run_checks") as fake_run_checks:
            fake_run_checks.return_value = []
            with redirect_stdout(output):
                result = doctor(["--model", "large"])

        self.assertEqual(result, 0)
        fake_run_checks.assert_called_once_with("qwen2.5-coder:7b", "http://127.0.0.1:11434")


if __name__ == "__main__":
    unittest.main()
