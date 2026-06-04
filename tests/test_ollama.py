import unittest
import urllib.error
from unittest.mock import patch

from gcommit.ollama import MAX_OLLAMA_RESPONSE_BYTES, post_ollama_json


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc, _traceback):
        return False

    def read(self, size=-1):
        if size == -1:
            return self.body
        return self.body[:size]


class OllamaTests(unittest.TestCase):
    def test_post_ollama_json_reports_unreachable_url(self):
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("connection refused")):
            with self.assertRaisesRegex(RuntimeError, r"Could not reach Ollama at http://localhost:11434/api/chat"):
                post_ollama_json("http://localhost:11434/api/chat", {"model": "test"})

    def test_post_ollama_json_rejects_oversized_response(self):
        response = FakeResponse(b"{" + (b" " * MAX_OLLAMA_RESPONSE_BYTES) + b"}")

        with patch("urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "Ollama returned too much data"):
                post_ollama_json("http://localhost:11434/api/chat", {"model": "test"})


if __name__ == "__main__":
    unittest.main()
