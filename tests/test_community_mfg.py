"""Small original source fragments exercise the extractor without upstream checkouts."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_mfg as mfg


class Source:
    def __init__(self, project, files):
        self.project = project
        self.data = files
        self.files = tuple(sorted(files))
        self.reads = []

    def text(self, path):
        self.reads.append(path)
        return self.data[path]


class CommunityMfg(unittest.TestCase):
    def test_fsr_offsets_are_bytes_in_the_identified_buffer(self):
        table = mfg.parse_fsr_table("{20,3,11,16},{21,4,17,21}")
        self.assertEqual(table[20]["display"], 12)
        self.assertEqual(table[21]["jitter"], 68)
        self.assertEqual(table[21]["motion_scale"], 84)
        self.assertEqual(table[21]["ratios"], 92)
        self.assertNotIn("slot", table[20])
        self.assertNotIn("counter", table[20])

    def test_unrecognized_variant_or_overlapping_members_require_review(self):
        for table in ("{20,4,6,7},{21,3,10,14}", "{20,3,13,18},{20,2,10,15}",
                      "{20,2,17,19},{22,4,18,20}", "{20,4,7,8},{21,3,6}"):
            with self.subTest(table=table), self.assertRaises(ValueError):
                mfg.parse_fsr_table(table)

    def test_fingerprint_keeps_weak_and_strong_evidence_distinct(self):
        names = {"demo": "Example renderer"}
        groups = mfg.parse_signatures(names, "demo weak folder runtime\n\ndemo strong module graph*.dll\n")
        self.assertEqual(groups["demo"]["weak"], [["folder", "runtime"]])
        self.assertEqual(groups["demo"]["strong"], [["module", "graph*.dll"]])
        for raw in ("demo weak exe example.exe", "unlisted strong exe game.exe", "demo guessed exe game.exe"):
            with self.assertRaises(ValueError):
                mfg.parse_signatures(names, raw)

    def test_evidence_comes_from_the_correct_host_and_scope(self):
        path = mfg.MROOT + "sample.cpp"
        sample = ("// view = hidden\nvoid collect() {\n /* view = old\n stale */\n"
                  " view = latest;\n}\nvoid present() {\n changed = true;\n}\n")
        src = Source(mfg.PORT, {path: sample, mfg.DROOT + "sample.cpp": "view = unrelated;"})
        tree = mfg.Tree(src)
        field = tree.field("camera", "hint", 60, "view", "sample.cpp", "view =", start="void collect")
        self.assertEqual((field["path"], field["line"]), (path, 5))
        with self.assertRaises(ValueError):
            tree.line("sample.cpp", "changed =", start="void collect")
        tree.add("example", "Example", "dx11", "Observed", {}, [field], "sample.cpp")
        self.assertEqual(tree.rows[0]["paths"], [path])
        self.assertEqual(src.reads, [path])

    def test_policy_thresholds_are_scoped_and_only_numeric(self):
        source = ("struct Trial {\n static constexpr double kTrim = -2e-3, kMinCount = 3u;\n};\n"
                  "class Other {\n static constexpr double kTrim = 4;\n};\n"
                  "// kTrim = 17;\n")
        self.assertEqual(mfg.controls(source, "Trim MinCount", "Trial"), {"trim": -0.002, "min_count": 3})
        with self.assertRaises(ValueError):
            mfg.controls(source, "Trim")
        self.assertEqual(mfg.shader_controls("#define COUNT 12u\n#define COST (COUNT + 3)\n"
                                             "static const float GAIN = 0.5;\n"),
                         {"count": 12, "gain": 0.5})

    def test_groups_match_private_host_registration(self):
        shader = ("[numthreads(2,4,8)] void BetaCS() {}\n"
                  "[numthreads(1,1,1)] void ExtraCS() {}\n")
        host = "dxbc::BetaCS; // dxbc::UnusedCS\n"
        self.assertEqual(mfg.compute_layout(shader, host), {"BetaCS": [2, 4, 8]})
        for other in (shader + shader, shader.replace("BetaCS", "GammaCS")):
            with self.assertRaises(ValueError):
                mfg.compute_layout(other, host)

    def test_state_maps_do_not_assume_common_mask_values(self):
        def sample(bit):
            return ("bool Test(int tag) noexcept { switch(tag) { case (1u << 0) | (1u << "
                    + bit + "): d3d12 = 0xB; return true; default: return false; } }")
        self.assertEqual(mfg.sdk_states(sample("4"), "Test"), {"17": 11})
        self.assertEqual(mfg.sdk_states(sample("6"), "Test"), {"65": 11})
        with self.assertRaises(ValueError):
            mfg.sdk_states(sample("unsupported"), "Test")

    def test_missing_dependency_or_unknown_project_cannot_inherit_evidence(self):
        with self.assertRaises(ValueError):
            mfg.extract(Source("example/other", {}))
        with self.assertRaises(ValueError):
            mfg.extract(Source(mfg.DASH, {}))


if __name__ == "__main__":
    unittest.main()
