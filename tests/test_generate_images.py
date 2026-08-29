import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import generate_images as gi


class LoadJsonTests(unittest.TestCase):
    def write_json(self, payload):
        tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False)
        with tmp:
            json.dump(payload, tmp, ensure_ascii=False)
        self.addCleanup(lambda: Path(tmp.name).unlink(missing_ok=True))
        return tmp.name

    def test_new_format_merges_common_prompts_and_defaults(self):
        path = self.write_json({
            "common_prompt": "best quality, @artist",
            "common_negative_prompt": "lowres",
            "defaults": {"steps": 30, "width": 832, "negative_prompt": "blurry"},
            "images": [
                {"filename": "a", "prompt": "1girl", "width": 1216},
                {"filename": "b", "prompt": "1boy", "negative_prompt": "bad hands"},
            ],
        })
        entries = gi.load_json(path)
        self.assertEqual(entries[0]["prompt"], "best quality, @artist, 1girl")
        self.assertEqual(entries[0]["negative_prompt"], "lowres, blurry")
        self.assertEqual(entries[0]["steps"], 30)
        self.assertEqual(entries[0]["width"], 1216)
        self.assertEqual(entries[1]["negative_prompt"], "lowres, blurry, bad hands")

    def test_legacy_array_is_still_supported(self):
        original = [{"filename": "legacy", "prompt": "1girl"}]
        path = self.write_json(original)
        self.assertEqual(gi.load_json(path), original)

    def test_images_must_be_list(self):
        path = self.write_json({"images": {"prompt": "wrong"}})
        with self.assertRaisesRegex(ValueError, "images"):
            gi.load_json(path)


class AuthTests(unittest.TestCase):
    @patch.dict(os.environ, {"NAI_API_KEY": "pst_test", "NAI_EMAIL": "x", "NAI_PASSWORD": "y"}, clear=True)
    @patch("generate_images.login")
    def test_api_key_has_priority(self, login_mock):
        token, description = gi.get_auth_token()
        self.assertEqual(token, "pst_test")
        self.assertIn("NAI_API_KEY", description)
        login_mock.assert_not_called()

    @patch.dict(os.environ, {"NAI_EMAIL": "mail@example.com", "NAI_PASSWORD": "pw"}, clear=True)
    @patch("generate_images.login", return_value="session_token")
    def test_email_login_fallback(self, login_mock):
        token, description = gi.get_auth_token()
        self.assertEqual(token, "session_token")
        self.assertIn("mail@example.com", description)
        login_mock.assert_called_once_with("mail@example.com", "pw")

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_auth_raises(self):
        with self.assertRaisesRegex(RuntimeError, "인증 정보"):
            gi.get_auth_token()


class PayloadTests(unittest.TestCase):
    def test_build_payload_uses_prompt(self):
        payload = gi.build_payload({"prompt": "best quality, 1girl", "steps": 31})
        self.assertEqual(payload["input"], "best quality, 1girl")
        self.assertEqual(payload["parameters"]["steps"], 31)
        self.assertEqual(
            payload["parameters"]["v4_prompt"]["caption"]["base_caption"],
            "best quality, 1girl",
        )

    def test_empty_prompt_rejected(self):
        with self.assertRaisesRegex(ValueError, "prompt"):
            gi.build_payload({"prompt": "  "})

    def test_filename_sanitization(self):
        self.assertEqual(gi.sanitize_filename('a:b/c*?"<>|'), "a_b_c______")


if __name__ == "__main__":
    unittest.main()
