"""Keep private render layouts and SDK calls separate during offline projection."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from community_unity import SIRIS, UNITY, WOTR
from project_research import compile_rules
from research_algorithms import binding_gap, equivalent, native_sr_path


def observation(value="depth", path="urp.cpp", role="depth", kind="binding", **details):
    return {"field": role, "kind": kind, "value": value, "path": path, "detail": details, "line": 10,
            "research_confidence": {"basis": "source-artifact", "score": 99}}


def record(key, stage, api="dx11", **terms):
    return {"id": key, "game_id": None, "engine": "Unity", "api": api, "license": "MIT",
            "match": {"pass": stage, **terms}}


def project(project_id, row, fields):
    job = {"facts": row | {"fields": fields}, "source_commit": "a" * 40, "version": 1}
    raw = [{"repository": project_id, "extractor": "community_unity", "jobs": {row["id"]: job}}]
    before = deepcopy(raw)
    rules, items = compile_rules(raw, {}, set(), "2026-12-29")
    assert before == raw and not rules and all(not status["rules"] for *_, status in items)
    return [s for *_, s in items]


class UnityObservations(unittest.TestCase):
    def test_optional_and_compatibility_fields_have_no_shader_slots(self):
        row = record("urp-17-compat-dx11", "urp-17-compat")
        base = {"binding": "managed-field"}
        fields = [observation(**base), observation(**base, optional=True), observation(**base, fallback=True),
                  observation(binding="global-texture"), observation(binding="unity-property"),
                  observation("motion-argument")]
        statuses = project(UNITY, row, fields)
        self.assertEqual({s["state"] for s in statuses}, {"unmapped"})
        self.assertEqual(len({s["reason"] for s in statuses}), len(fields))
        self.assertIn("Optional", statuses[1]["reason"])
        self.assertIsNone(binding_gap(UNITY, row, fields[0] | {"method": "shader.srv"}))
        self.assertIsNone(binding_gap("other/example", row | {"engine": "Another"}, fields[0]))

    def test_sdk_inputs_are_not_direct_reads(self):
        calls = [(UNITY, "ngx-dx11", "ngx", "dx11", "ngx.cpp"),
                 (UNITY, "ngx-dx12", "ngx", "dx12", "ngx.cpp"),
                 (WOTR, "wotr-dlss", "dlss", "dx11", "native/WotRUpscaler.cpp"),
                 (SIRIS, "siris-sr", "dlss", "vulkan", "dlss-bridge/src/bridge.cpp")]
        for repository, key, stage, api, path in calls:
            with self.subTest(repository=repository, api=api):
                row = record(key, stage, api, protocol="ngx")
                item = observation(path=path)
                status, = project(repository, row, [item])
                self.assertEqual(status["state"], "native")
                self.assertIn("unverified", status["reason"])
                self.assertIsNone(native_sr_path(repository, row | {"api": "dx9"}, item))
                self.assertIsNone(native_sr_path(repository, row, item | {"path": "unrelated.cpp"}))

    def test_private_compute_slots_and_fg_indices_stay_private(self):
        row = record("wotr-camera", "camera-motion")
        field = observation("render-depth", path="native/WotRUpscaler.cpp", bank="srv") | {"words": [0]}
        status, = project(WOTR, row, [field])
        self.assertIn("compute layout", status["reason"])
        row = record("siris-frame-generation", "dlss-g", "vulkan") | {"engine": "Minecraft"}
        entries = [observation("mvec-scale", "dlss-bridge/src/bridge.h", "motion", float_index=66),
                   observation("combined-depth", "dlss-bridge/src/bridge.cpp", image_index=0)]
        constants, image = project(SIRIS, row, entries)
        self.assertIn("JNI", constants["reason"])
        self.assertIn("DLSS-G", image["reason"])
        self.assertEqual([constants["state"], image["state"]], ["unmapped", "unmapped"])

    def test_halton_comparison_keeps_phase_rules_and_scope(self):
        row = record("wotr-after-post", "after-post")
        item = observation("centered-halton-2-3", "managed/Jitter.cs", "jitter", "algorithm",
                           phase_range=[8, 96], phase_factor=8, phase_driver="squared-output-to-render-width-ratio",
                           bases=[2, 3], center=0.5, rounding="ceil", index="advance-modulo-then-one-based")
        status, = project(WOTR, row, [item])
        self.assertEqual(status["state"], "existing")
        self.assertIn("JitterPhases", status["reason"])
        self.assertIsNone(equivalent(SIRIS, row, item))
        for change in ({"phase_range": [8, 64]}, {"rounding": "nearest"}, {"center": 0}):
            self.assertIsNone(equivalent(WOTR, row, item | {"detail": item["detail"] | change}))


if __name__ == "__main__":
    unittest.main()
