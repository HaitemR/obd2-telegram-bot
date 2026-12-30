import base64, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
import analyze, webhook as bot

class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.orig = bot.gemini
        bot.gemini = lambda parts, attempts=2, timeout=45: "MOCK ANSWER " + parts[-1]["text"][:40]
        analyze._hits.clear(); analyze._global_hits.clear()
    def tearDown(self):
        bot.gemini = self.orig
    def test_text_ok(self):
        s, o = analyze.analyze({"text": "P0301 Corolla 2018"})
        self.assertEqual(s, 200); self.assertIn("MOCK ANSWER", o["answer"])
    def test_empty_rejected(self):
        self.assertEqual(analyze.analyze({})[0], 400)
    def test_language_requirement_injected(self):
        s, o = analyze.analyze({"text": "P0171 answer in German"})
        self.assertIn("LANGUAGE REQUIREMENT", o["answer"])
    def test_image_ok(self):
        b64 = base64.b64encode(b"\xff\xd8\xff fake jpeg").decode()
        s, o = analyze.analyze({"text": "warm idle", "media_base64": b64, "mime": "image/jpeg"})
        self.assertEqual(s, 200)
    def test_unsupported_mime_rejected(self):
        b64 = base64.b64encode(b"hello").decode()
        self.assertEqual(analyze.analyze({"media_base64": b64, "mime": "application/pdf"})[0], 400)
    def test_oversize_image_rejected(self):
        b64 = base64.b64encode(b"x" * (bot.MAX_IMAGE_BYTES + 1)).decode()
        s, o = analyze.analyze({"media_base64": b64, "mime": "image/png"})
        self.assertEqual(s, 400); self.assertIn("too large", o["error"])
    def test_bad_base64_rejected(self):
        self.assertEqual(analyze.analyze({"media_base64": "!!!", "mime": "image/png"})[0], 400)
    def test_rate_limit(self):
        for _ in range(analyze.DEVICE_HOURLY_CAP):
            self.assertFalse(analyze._rate_limited("dev|1.2.3.4"))
        self.assertTrue(analyze._rate_limited("dev|1.2.3.4"))
        self.assertFalse(analyze._rate_limited("other|1.2.3.4"))

if __name__ == "__main__":
    unittest.main()

class AnnotateTests(unittest.TestCase):
    def setUp(self):
        self.orig = bot.gemini
        bot.gemini = lambda parts, attempts=2, timeout=45: '{"found": true, "part": "ignition coil", "x": 450, "y": 560, "confidence": "medium", "note": "verify cylinder numbering"}'
    def tearDown(self):
        bot.gemini = self.orig
    def test_annotate_ok(self):
        b64 = base64.b64encode(b"\xff\xd8\xff fake").decode()
        s, o = analyze.analyze({"mode": "annotate", "text": "P0301 Corolla 2018", "media_base64": b64, "mime": "image/jpeg"})
        self.assertEqual(s, 200); self.assertEqual(o["annotation"]["x"], 450)
    def test_annotate_needs_photo(self):
        self.assertEqual(analyze.analyze({"mode": "annotate", "text": "P0301"})[0], 400)
    def test_annotate_bad_json_from_model(self):
        bot.gemini = lambda parts, attempts=2, timeout=45: "I cannot tell"
        b64 = base64.b64encode(b"\xff\xd8\xff fake").decode()
        self.assertEqual(analyze.analyze({"mode": "annotate", "text": "P0301", "media_base64": b64, "mime": "image/jpeg"})[0], 502)

class NumberingHintTests(unittest.TestCase):
    def test_renault_gearbox_end(self):
        self.assertIn("gearbox", analyze.numbering_hint("P0301 Renault Symbol 2019"))
    def test_toyota_timing_end(self):
        self.assertIn("timing-chain", analyze.numbering_hint("P0301 Toyota Corolla"))
    def test_unknown_warns(self):
        self.assertIn("verify", analyze.numbering_hint("P0301 some car"))

class AnnotateValidationTests(unittest.TestCase):
    def setUp(self):
        self.orig = bot.gemini
    def tearDown(self):
        bot.gemini = self.orig
    def _run(self, raw):
        bot.gemini = lambda parts, attempts=2, timeout=45: raw
        b64 = base64.b64encode(b"\xff\xd8\xff fake").decode()
        return analyze.analyze({"mode": "annotate", "text": "P0301", "media_base64": b64, "mime": "image/jpeg"})
    def test_coordinates_clamped(self):
        s, o = self._run('{"found": true, "part": "coil", "x": 1500, "y": -50, "confidence": "sure", "note": "n"}')
        self.assertEqual((o["annotation"]["x"], o["annotation"]["y"]), (1000, 0))
        self.assertEqual(o["annotation"]["confidence"], "low")
    def test_found_without_coordinates_becomes_not_found(self):
        s, o = self._run('{"found": true, "part": "coil", "x": null, "y": null}')
        self.assertFalse(o["annotation"]["found"])
