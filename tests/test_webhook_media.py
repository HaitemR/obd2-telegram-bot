import importlib.util
import pathlib
import unittest
from unittest import mock

WEBHOOK_PATH = pathlib.Path(__file__).resolve().parents[1] / "api" / "webhook.py"
spec = importlib.util.spec_from_file_location("obd_webhook", WEBHOOK_PATH)
webhook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(webhook)


class MediaHandlingTests(unittest.TestCase):
    def setUp(self):
        webhook._SEEN_UPDATES.clear()
        self.tg_calls = []
        self.gemini_calls = []

        def fake_tg(method, payload, timeout=10):
            self.tg_calls.append((method, payload))
            if method == "getFile":
                return {"ok": True, "result": {"file_path": "files/media.bin"}}
            return {"ok": True, "result": {}}

        def fake_gemini(parts, attempts=2, timeout=25):
            self.gemini_calls.append(
                {"parts": parts, "attempts": attempts, "timeout": timeout})
            return "diagnosis"

        self._patches = [
            mock.patch.object(webhook, "tg", fake_tg),
            mock.patch.object(webhook, "gemini", fake_gemini),
            mock.patch.object(
                webhook, "download_media",
                lambda media, timeout=15: (media["mime_type"], "AAAA")),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def sent_texts(self):
        return [payload["text"] for method, payload in self.tg_calls
                if method == "sendMessage"]

    def last_prompt(self):
        return self.gemini_calls[-1]["parts"][0]["text"]

    def last_inline_mime(self):
        return self.gemini_calls[-1]["parts"][1]["inline_data"]["mime_type"]

    def test_video_with_caption_is_analysed_as_video_not_text(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "caption": "Renault Symbol 2019, P0171, warm idle",
            "video": {"file_id": "v1", "duration": 30, "file_size": 2_000_000,
                      "mime_type": "video/mp4"},
        }})
        self.assertEqual(len(self.gemini_calls), 1)
        self.assertEqual(self.last_inline_mime(), "video/mp4")
        self.assertIn("video recording of OBD-II live data", self.last_prompt())
        self.assertIn("Renault Symbol 2019", self.last_prompt())
        self.assertEqual(self.gemini_calls[-1]["attempts"], 1)
        self.assertTrue(any("Video received" in text for text in self.sent_texts()))
        self.assertIn("diagnosis", self.sent_texts())

    def test_video_note_without_caption(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "video_note": {"file_id": "vn1", "duration": 20, "file_size": 1_000_000},
        }})
        self.assertEqual(self.last_inline_mime(), "video/mp4")
        self.assertIn("No caption was provided", self.last_prompt())

    def test_document_screenshot_png(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "caption": "warm idle, STFT high",
            "document": {"file_id": "d1", "file_name": "live-data.png",
                         "mime_type": "image/png", "file_size": 500_000},
        }})
        self.assertEqual(self.last_inline_mime(), "image/png")
        self.assertIn("live data", self.last_prompt())

    def test_document_video_mov_normalises_mime(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "document": {"file_id": "d2", "file_name": "live.mov",
                         "mime_type": "video/quicktime", "file_size": 3_000_000},
        }})
        self.assertEqual(self.last_inline_mime(), "video/mov")

    def test_photo_prompt_is_live_data_aware(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "photo": [{"file_id": "small"}, {"file_id": "large", "file_size": 400_000}],
        }})
        self.assertEqual(self.last_inline_mime(), "image/jpeg")
        self.assertIn("live data", self.last_prompt())
        self.assertIn("fault codes or warning lights", self.last_prompt())

    def test_oversize_video_is_rejected_before_gemini(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "video": {"file_id": "big", "duration": 30,
                      "file_size": 20 * 1024 * 1024, "mime_type": "video/mp4"},
        }})
        self.assertEqual(self.gemini_calls, [])
        self.assertTrue(any("14 MB" in text for text in self.sent_texts()))

    def test_overlong_video_is_rejected_before_gemini(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "video": {"file_id": "long", "duration": 180,
                      "file_size": 2_000_000, "mime_type": "video/mp4"},
        }})
        self.assertEqual(self.gemini_calls, [])
        self.assertTrue(any("trim it" in text for text in self.sent_texts()))

    def test_unsupported_document_gets_guidance_not_silence(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "document": {"file_id": "pdf", "file_name": "manual.pdf",
                         "mime_type": "application/pdf", "file_size": 100_000},
        }})
        self.assertEqual(self.gemini_calls, [])
        self.assertTrue(any("live data screenshots" in text for text in self.sent_texts()))

    def test_text_code_still_works(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "text": "P0301 Toyota Corolla 2018 1.6 petrol",
        }})
        self.assertEqual(len(self.gemini_calls), 1)
        self.assertEqual(self.gemini_calls[-1]["parts"],
                         [{"text": "P0301 Toyota Corolla 2018 1.6 petrol"}])
        self.assertIn("diagnosis", self.sent_texts())

    def test_live_command_explains_safe_recording(self):
        webhook.handle_update({"message": {"chat": {"id": 1}, "text": "/live"}})
        self.assertEqual(self.gemini_calls, [])
        joined = "\n".join(self.sent_texts())
        self.assertIn("never record while driving", joined)
        self.assertIn("STFT", joined)
        self.assertIn("60 seconds", joined)

    def test_system_prompt_forbids_invented_values(self):
        self.assertIn("Never invent", webhook.SYSTEM)
        self.assertIn("What I can read", webhook.SYSTEM)
        self.assertIn("confirming test", webhook.SYSTEM)

    def test_limits_are_the_documented_ones(self):
        self.assertEqual(webhook.MAX_VIDEO_SECONDS, 60)
        self.assertEqual(webhook.MAX_VIDEO_BYTES, 14 * 1024 * 1024)
        self.assertEqual(webhook.MAX_IMAGE_BYTES, 12 * 1024 * 1024)

    def test_answer_chunks_escape_before_measuring(self):
        chunks = webhook.answer_chunks("<10% & >0 " * 400)
        self.assertTrue(all(len(chunk) <= 3500 for chunk in chunks))
        self.assertIn("&lt;10%", chunks[0])

    def test_duplicate_update_is_not_processed_twice(self):
        update = {"update_id": 42, "message": {
            "chat": {"id": 1}, "text": "P0301 Corolla 2018"}}
        webhook.handle_update(update)
        webhook.handle_update(update)
        self.assertEqual(len(self.gemini_calls), 1)

    def test_gif_animation_is_read_as_image(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "animation": {"file_id": "g1", "file_name": "live.gif",
                          "mime_type": "image/gif", "file_size": 300_000,
                          "duration": 5},
        }})
        self.assertEqual(self.last_inline_mime(), "image/gif")

    def test_mp4_duration_probe_and_document_limit(self):
        import struct
        mvhd = b"mvhd" + bytes([0, 0, 0, 0]) + struct.pack(">IIII", 0, 0, 1000, 180000)
        data = b"\x00\x00\x00\x18ftypmp42" + mvhd
        self.assertEqual(webhook.mp4_duration_seconds(data), 180.0)
        media = {"kind": "video", "duration": None, "source": "document"}
        with self.assertRaises(webhook.MediaError):
            webhook.check_video_duration(media, data)
        with self.assertRaises(webhook.MediaError):
            webhook.check_video_duration(media, b"not a video")

    def test_truncated_gemini_answer_is_labelled(self):
        data = {"candidates": [{
            "finishReason": "MAX_TOKENS",
            "content": {"parts": [{"text": "partial diagnosis"}]},
        }]}
        self.assertIn("cut short", webhook.gemini_text(data))

    def test_photo_falls_back_to_smaller_size_over_cap(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "photo": [{"file_id": "small", "file_size": 400_000},
                      {"file_id": "huge", "file_size": 20 * 1024 * 1024}],
        }})
        self.assertEqual(len(self.gemini_calls), 1)

    def test_explicit_language_request_in_english(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "text": "P0301 Corolla 2018, answer in German please",
        }})
        prompt = self.gemini_calls[-1]["parts"][0]["text"]
        self.assertIn("LANGUAGE REQUIREMENT", prompt)
        self.assertIn("German", prompt)
        self.assertIn("P0301 Corolla 2018", prompt)

    def test_explicit_language_request_in_other_languages(self):
        self.assertEqual(webhook.requested_language("réponds en espagnol"), "espagnol")
        self.assertEqual(webhook.requested_language("Antworte auf Französisch"), "Französisch")
        self.assertEqual(webhook.requested_language("جاوب بالدارجة"), "دارجة")
        self.assertEqual(webhook.requested_language("answer in Moroccan Darija in Latin letters"),
                         "Moroccan Darija in Latin letters")
        self.assertIsNone(webhook.requested_language("P0301 Corolla 2018 shakes at idle"))

    def test_media_caption_language_request(self):
        webhook.handle_update({"message": {
            "chat": {"id": 1},
            "caption": "warm idle live data, answer in Spanish",
            "photo": [{"file_id": "p1", "file_size": 400_000}],
        }})
        self.assertIn("LANGUAGE REQUIREMENT", self.last_prompt())
        self.assertIn("Spanish", self.last_prompt())

    def test_system_prompt_language_rule_overrides_message_language(self):
        self.assertIn("highest priority", webhook.SYSTEM)
        self.assertIn("including every", webhook.SYSTEM)
        self.assertIn("whatever it is", webhook.SYSTEM)


if __name__ == "__main__":
    unittest.main()
