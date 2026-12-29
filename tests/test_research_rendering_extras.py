"""Source-only fixtures with changed controls, timings and evidence positions."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import research_rendering_extras as extras
from research import adapter
from community_danish import Reader


def source(files, repo="ReunionTweaks"):
    return SimpleNamespace(project="GreatDanish1026/" + repo, files=files, text=files.__getitem__)


class RenderingExtrasTests(unittest.TestCase):
    def test_source_dispatch_preserves_mod_and_renderer_observations(self):
        for project in extras.PROJECTS:
            self.assertEqual(adapter(project), extras.__name__)
        self.assertEqual(adapter("GreatDanish1026/RE4DLSS"), "community_re")
        self.assertEqual(adapter("GreatDanish1026/StrayDLSS"), "community_danish")

    def test_only_active_choice_assignments_and_their_source_positions(self):
        text = '''auto unused = {L"r.Noise", L"100"};
std::vector<Option> g_options = {
    {"View", "History", "TestHistory", "Example", "r.Explanation", L"r.NotARequest",
     {{"Default", 0, {}},
      {"Custom", 6, {{L"r.TSR.Example", L"0"}, {L"r.Target", L"-0.75"}}}}},
    {kPostTab, "Post", "TestSharp", "Sharpen", "", nullptr,
     {{"Low", 7, {{L"r.Tonemapper.Sharpen", L"0.25"}}}}},
};'''
        fields = list(extras._settings(Reader(source({"src/main.cpp": text}))))
        self.assertEqual([f["value"] for f in fields], ["TestHistory", "TestSharp"])
        self.assertEqual([f["line"] for f in fields], [3, 6])
        self.assertEqual(fields[0]["detail"]["choices"],
                         [{"choice": 6, "requests": {"r.TSR.Example": 0, "r.Target": -0.75}, "line": 5}])
        self.assertEqual(fields[1]["field"], "post-processing")
        self.assertTrue(all(f["kind"] == "hint" and "method" not in f for f in fields))

    def test_empty_ray_tracing_preset_does_not_own_the_next_request(self):
        text = '''    {"Unchanged", "Leave as is", {}},
    {"Alternate", "Prefer a multiplier", {{L"r.Example", -3}}},
    {"Fine",
     "Two adjustments",
     {{L"r.Example", 99}, {L"r.Weight", 0.73}}},'''
        presets = extras._rt_requests(text)
        self.assertEqual(presets, {"Unchanged": {}, "Alternate": {"r.Example": -3},
                                   "Fine": {"r.Example": 99, "r.Weight": .73}})
        with self.assertRaisesRegex(ValueError, "presets"):
            extras._rt_requests(text.replace("0.73", "derived_value"))

    def test_changed_measurement_windows_remain_cpu_observations(self):
        text = """QueryPerformanceCounter(&t);
if (!ms || !focused || ms > 450) return;
settleMs = 70, sampleMs = 180;
if (perOption) g_measure.settleMs = 20, g_measure.sampleMs = 80;
auto m = g_measure.perOption ? (r.front() + r.back()) / 2 : r.front();
++g_asBuilds;
++g_rayDispatches;
void RayTracingOnPresent() {
if (now - last < 1250) return;
a = as - prevAs; b = rays - prevRays;
}"""
        observations = list(extras._timing(Reader(source({"src/main.cpp": text}))))
        focus, windows, counts = [f["detail"] for f in observations]
        self.assertEqual(focus["max_ms"], 450)
        self.assertFalse(focus["gpu_duration"])
        self.assertEqual(windows["preset"], [70, 180])
        self.assertEqual(windows["per_option"], [20, 80])
        self.assertEqual(counts["min_interval_ms"], 1250)
        self.assertTrue(all(f["kind"] == "algorithm" for f in observations))

    def test_overlay_output_is_scoped_to_ui(self):
        text = """void tint() {
rgb = SrgbToLinear(c.rgb) * (WHITE / 93.0);
c.rgb = Pq(to2020 * rgb);
}"""
        field = extras._overlay(Reader(source({"ui.frag": text}, "SessionScope")), "ui.frag")
        self.assertEqual(field["detail"]["scRGB_reference_nits"], 93)
        self.assertEqual(field["detail"]["applies_to"], "overlay RGB only")
        self.assertEqual(field["line"], 2)
        self.assertNotIn("method", field)

    def test_gameplay_only_retains_a_cited_empty_result(self):
        files = {"README.md": "This example adjusts the ammo reserve.", "src/main.cpp": ""}
        [entry] = extras.extract(source(files, "TSC2NoReload"))
        self.assertEqual(entry["fields"], [])
        self.assertEqual(set(entry["paths"]), set(files))
        self.assertIn("ammunition", entry["reason"])
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            extras.extract(source(files, "UnknownProject"))


if __name__ == "__main__":
    unittest.main()
