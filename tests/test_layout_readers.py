"""Shared contracts for observed input locations, independent of shader signatures."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_catalog import fixture
import catalog as db
from project_research import assign_readings
from research_sessions import observed_rules


def supported(api, method, field, fmt, words, value=None, route="native"):
    return db.implemented_reader(dict(api=api, route=route, match={}),
                                 dict(method=method, field=field, format=fmt, words=words,
                                      value=method if value is None else value))


class LayoutReaders(unittest.TestCase):
    def test_location_is_not_verification(self):
        for method, field, fmt, value, words in (
                ("layer.capture", "hudless", 24, "layer.capture", [1, 0]),
                ("dx11.unity.camera", "motion", 34, "velocity", [0])):
            data = fixture()
            rule = data["rules"][0]
            row = rule["fields"][0]
            row.update(method=method, field=field, format=fmt, value=value, words=words)
            c = row["confidence"]
            c.update(state="learning", source="hint", score=55, verified_sessions=0, last_verified_at=None)
            self.assertTrue(db.implemented_reader(rule, row))
            db.validate_catalog(data)
            self.assertEqual(c["state"], "learning")
            status = {}
            sample = dict(report="capture", proof=False, conflict=False, consumers=[], score=None)
            observed = rule | {"fields": [row | {"detail": {"samples": [sample]}}]}
            published = observed_rules(observed, [({}, status)], {"example": data["games"][0]},
                                       {"capture": data["reports"][0]}, {}, {}, assign_readings, "test-")
            self.assertEqual((published, status["state"]), ({}, "hint"))
            c.update(state="confirmed", score=96)
            with self.assertRaisesRegex(db.Invalid, "confirmation lacks reviewed evidence"):
                db.validate_catalog(data)

    def test_layer_capture_and_input_ordinals(self):
        self.assertTrue(supported("dx11", "layer.capture", "hudless", 28, [7, 0]))
        self.assertTrue(supported("dx12", "layer.capture", "hudless", 10, [3, 0], route="bridge"))
        self.assertFalse(supported("dx11", "layer.capture", "hudless", 24, [1, 1]))
        self.assertFalse(supported("dx11", "layer.capture", "hudless", 24, [8, 0]))
        self.assertFalse(supported("dx11", "layer.capture", "hudless", 24, [1, 0], route="carrier"))
        self.assertTrue(supported("dx10", "layer.picture", "layers", 87, [4, 15], route="bridge"))
        self.assertFalse(supported("dx11", "layer.picture", "layers", 28, [4, 16]))
        self.assertTrue(supported("dx11", "layer.panel", "ui", 27, [5, 4]))
        self.assertTrue(supported("dx12", "layer.panel", "ui", 28, [5, 2]))
        self.assertFalse(supported("dx12", "layer.panel", "ui", 28, [5, 3]))
        self.assertFalse(supported("dx12", "layer.panel", "layers", 28, [5, 0]))

    def test_attachments(self):
        for role in ("motion", "depth"):
            self.assertTrue(supported("dx9ex", role + ".legacy-attachment", role, 88,
                                      [0, 0x5a544e49, 12, 34], "attachment", "bridge"))
        self.assertFalse(supported("dx10", "depth.legacy-attachment", "depth", 28, [0, 45], "attachment", "bridge"))
        self.assertTrue(supported("dx12", "depth.attachment", "depth", 0, [95], "dsv"))
        self.assertFalse(supported("dx12", "depth.attachment", "depth", 0, [96], "dsv"))

    def test_phase_and_region_units(self):
        self.assertTrue(supported("dx11", "jitter.pass", "jitter", 0, [0, 114, 80, 2, 0, 1]))
        self.assertFalse(supported("dx11", "jitter.pass", "jitter", 0, [0, 3, 8, 0, 1, 1]))
        self.assertTrue(supported("dx11", "jitter.unreal", "jitter", 0, [137]))
        self.assertFalse(supported("dx11", "jitter.unreal", "jitter", 0, [138]))
        self.assertTrue(supported("dx9ex", "jitter.temporal", "jitter", 28, [0, 12, 8], "pixels", "bridge"))
        self.assertTrue(supported("dx12", "jitter.temporal", "jitter", 0, [3, 1022, 4], "clip"))
        self.assertFalse(supported("dx12", "jitter.temporal", "jitter", 28, [3, 1023, 4], "uv"))
        self.assertTrue(supported("dx12", "jitter.temporal", "jitter", 10, [1, 248], "unreal"))
        self.assertTrue(supported("opengl", "dimensions.temporal", "dimensions", 28, [1, 253], "unreal.rect", "bridge"))
        self.assertFalse(supported("dx12", "dimensions.temporal", "dimensions", 10, [0, 254], "unreal.rect"))

    def test_fsr_sources(self):
        self.assertTrue(supported("dx12", "sr.fsr2.constants", "sr", 0, [3], "cbv"))
        self.assertFalse(supported("dx12", "sr.fsr2.constants", "sr", 0, [4], "cbv"))
        self.assertTrue(supported("dx12", "sr.fsr2.constants", "sr", 0, [7, 122, 124], "cbv", "bridge"))
        self.assertFalse(supported("dx12", "sr.fsr2.constants", "sr", 0, [0, 8, 9], "cbv"))


if __name__ == "__main__":
    unittest.main()
