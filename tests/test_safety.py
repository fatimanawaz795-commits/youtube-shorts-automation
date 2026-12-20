"""The tool must stay read-only. These tests fail if anyone adds a write path."""

import re
import unittest
from pathlib import Path

from channel_manager import auth

PACKAGE = Path(__file__).resolve().parents[1] / "channel_manager"
# Chained Google API resource calls that modify things: youtube.videos().update(...), .insert(...), etc.
WRITE_CALL = re.compile(r"\)\s*\.\s*(insert|update|delete|set|rate|markAsSpam|setModerationStatus|bind|transition)\s*\(")
FORBIDDEN_TEXT = ("MediaFileUpload", "media_body", "thumbnails()", "youtube.upload", "youtube.force-ssl", "youtubepartner")


class ReadOnlyTests(unittest.TestCase):
    def sources(self):
        return {p.name: p.read_text(encoding="utf-8") for p in PACKAGE.glob("*.py")}

    def test_all_oauth_scopes_are_readonly(self):
        self.assertTrue(auth.SCOPES)
        for scope in auth.SCOPES:
            self.assertTrue(scope.endswith(".readonly"), scope)

    def test_no_write_api_calls_in_package(self):
        for name, text in self.sources().items():
            code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
            self.assertIsNone(WRITE_CALL.search(code), f"{name} contains a write-style API call")

    def test_no_upload_or_media_code(self):
        for name, text in self.sources().items():
            if name == "api.py":
                continue  # api.py documents the rule in prose; checked separately below
            for needle in FORBIDDEN_TEXT:
                self.assertNotIn(needle, text, f"{name} mentions {needle}")
        api = self.sources()["api.py"]
        for needle in ("MediaFileUpload", "media_body", "force-ssl"):
            self.assertNotIn(needle, api)

    def test_no_video_tooling(self):
        for name, text in self.sources().items():
            for needle in ("ffmpeg", "espeak", "ollama", "subprocess"):
                self.assertNotIn(needle, text.lower(), f"{name} references {needle}")

    def test_active_workflows_do_not_publish(self):
        workflows = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        for path in workflows.glob("*.yml"):
            text = path.read_text(encoding="utf-8").lower()
            for needle in ("upload-private-test", "shorts.cli", "ffmpeg", "ollama"):
                self.assertNotIn(needle, text, f"{path.name} references {needle}")


if __name__ == "__main__":
    unittest.main()
