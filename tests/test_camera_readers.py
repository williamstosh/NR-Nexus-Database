"""Camera locations promoted from local observations to reviewed catalog rules."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_catalog import fixture
import catalog as db


class CameraReaders(unittest.TestCase):
    def reading(self, api, method, words, **changes):
        data = fixture()
        game, report, rule = (data[name][0] for name in ("games", "reports", "rules"))
        game["apis"] = [api]
        game["settings"][0]["fields"] = ["camera"]
        rule["api"] = report["api"] = api
        reading = rule["fields"][0]
        value = "matrix" if api == "dx12" else method
        reading.update(field="camera", method=method, format=0, value=value, words=words)
        reading.update(changes)
        return data

    def test_reviewed_vs_position(self):
        data = self.reading("dx11", "camera.vs", [4, 68, 0, 1])
        rule = data["rules"][0]
        confidence = rule["fields"][0]["confidence"]
        confidence.update(source="local", score=96, verified_sessions=2)
        with self.assertRaisesRegex(db.Invalid, "confirmation lacks reviewed evidence"):
            db.validate_catalog(data)
        confidence.update(source="nexus", evidence_ids=["unlinked"])
        with self.assertRaisesRegex(db.Invalid, "confirmation lacks reviewed evidence"):
            db.validate_catalog(data)
        confidence.update(evidence_ids=["capture"])
        db.validate_catalog(data)
        for scope in ("shader", "motion-family"):
            rule["match"] = {"scope": scope}
            with self.subTest(scope=scope), self.assertRaisesRegex(db.Invalid, "unimplemented confirmed reader"):
                db.validate_catalog(data)

    def test_camera_locations(self):
        for api, method, words in (
            ("dx9", "camera.vs", [0, 8, 0, 1]),
            ("dx10", "camera.vs", [13, 0, 2, 1]),
            ("opengl", "camera.vs", [1, 4096, 1, 0]),
            ("dx11", "camera.pass", [0, 100, 0, 0]),
            ("dx11", "camera.pass", [1, 548, 2, 1]),
            ("dx11", "camera.unreal", [132, 144]),
            ("dx12", "camera.vs.root", [23, 32, 1, 2]),
            ("dx12", "camera.vs.upload", [23, 16, 1008, 0, 0]),
        ):
            with self.subTest(api=api, method=method, words=words):
                db.validate_catalog(self.reading(api, method, words))

    def test_unsupported_locations(self):
        for api, method, words in (
            ("dx12", "camera.vs", [4, 68, 0, 1]),
            ("vulkan", "camera.vs", [4, 68, 0, 1]),
            ("dx11", "camera.vs", [4, 68, 0]),
            ("dx11", "camera.vs", [14, 68, 0, 1]),
            ("dx11", "camera.vs", [4, 69, 0, 1]),
            ("dx11", "camera.vs", [4, 0xfffffffc, 0, 1]),
            ("dx11", "camera.vs", [4, 68, 3, 1]),
            ("dx11", "camera.vs", [4, 68, 0, 2]),
            ("dx10", "camera.pass", [0, 0, 0, 0]),
            ("dx11", "camera.pass", [2, 0, 0, 0]),
            ("dx11", "camera.pass", [0, 100, 1, 0]),
            ("dx11", "camera.pass", [1, 568, 0, 0]),
            ("dx11", "camera.unreal", [0, 11]),
            ("dx11", "camera.unreal", [0, 145]),
            ("dx12", "camera.vs.root", [24, 0, 0, 0]),
            ("dx12", "camera.vs.root", [0, 36, 1, 2]),
            ("dx12", "camera.vs.root", [0, 0, 2, 1]),
            ("dx12", "camera.vs.upload", [0, 0, 1008, 1, 1]),
            ("dx12", "camera.vs.upload", [0, 0xffffffff, 0, 0, 0]),
            ("dx12", "camera.vs.upload", [0, 0, 0, 0, 3]),
            ("dx12", "camera.vs.other", [0, 0, 0, 1]),
        ):
            with self.subTest(api=api, method=method, words=words), self.assertRaises(db.Invalid):
                db.validate_catalog(self.reading(api, method, words))
        for change in ({"format": 34}, {"field": "motion"}, {"value": "matrix"}):
            with self.subTest(change=change), self.assertRaises(db.Invalid):
                db.validate_catalog(self.reading("dx11", "camera.vs", [4, 68, 0, 1], **change))


if __name__ == "__main__":
    unittest.main()
