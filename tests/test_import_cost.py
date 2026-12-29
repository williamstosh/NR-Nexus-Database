"""Synthetic replay of selected Scene Feed cost periods without any game or collector."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog as db
import import_nexus as importer

KIND = "scene-feed-cost"


def cadence(n, milliseconds):
    return dict(n=n, p99_ms=milliseconds, p999_ms=milliseconds + 2, fps=60,
                stutters=1, stutter_ms=42, excess_ms=9, intervals=[{"private": "not exported"}])


def fixture():
    sample = dict(window=dict(name="exterior", start=10, end=80), seconds=7,
                  source=dict(frames=16, cadence=cadence(15, 12), gpu_copy=None),
                  display=dict(receipts={"HU": 9, "OU": 1}, complete=False,
                               hardware_content=cadence(7, 18), os_content=cadence(9, 99)),
                  consumers=None, consumer_streams=None, cameras=None, dev=None)
    overlap = deepcopy(sample)
    overlap["window"].update(name="capture", start=1, end=101)
    overlap["source"]["frames"] = 66
    return dict(schema="scene-feed-cost/1", threshold_ms=33, identity=dict(pid=3456789),
                context={"private": "never export"}, periods={"exterior": sample, "capture": overlap})


def binding(name, direct):
    return dict(binding=name, method="motion.decode" if name == "decode" else "dx11.temporal",
                field="motion" if name == "decode" else name, source="local", direct=direct,
                layout="deadbeef12345678", format=34)


def stream(consumer, frames, *rules, motion="discovered", depth="discovered"):
    return dict(consumer=consumer, frames=frames, motion=motion, depth=depth, rules=list(rules) or None)


class CostImportTests(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()
        self.sample = self.raw["periods"]["exterior"]

    def metrics(self):
        return importer.extract(KIND, self.raw, period="exterior")["metrics"]

    def test_mixed_display_is_only_contiguous_hardware_and_separate_application(self):
        self.sample["metrics"] = dict(p99_ms=99, display_fps=200)
        result = self.metrics()
        self.assertEqual((result["base_frames"], result["base_p99_ms"], result["base_p999_ms"]), (16, 12, 14))
        self.assertEqual((result["hardware_receipts"], result["os_only_receipts"]), (9, 1))
        self.assertEqual((result["hardware_run_intervals"], result["hardware_run_p99_ms"]), (7, 18))
        self.assertEqual((result["hardware_run_stutters"], result["hardware_run_stutter_ms"]), (1, 42))
        self.assertEqual((result["hardware_receipt_fraction"], result["mixed_clocks"]), (.9, 1))
        self.assertIsNone(result["display_fps"])
        self.assertIsNone(result["p99_ms"])
        self.assertNotIn("base_gpu_copy_p99_ms", result)
        self.assertEqual(importer.extract(KIND, self.raw, "capture")["metrics"]["base_frames"], 66)

    def test_no_application_clock_or_receipt_does_not_invent_zero(self):
        self.sample["source"] = None
        display = self.sample["display"]
        display.update(receipts={"HU": 8}, complete=True)
        complete = self.metrics()
        self.assertIsNone(complete["base_frames"])
        self.assertIsNone(complete["base_p99_ms"])
        self.assertEqual((complete["display_fps"], complete["p999_ms"], complete["mixed_clocks"]), (60, 20, 0))
        display.update(receipts={"OU": 9}, complete=False)
        self.assertIsNone(self.metrics()["hardware_run_p99_ms"])
        display.update(receipts={"HB": 8, "HG": 2, "HR": 1}, reason="ambiguous_plane")
        self.assertIsNone(self.metrics()["hardware_run_p99_ms"])
        self.assertEqual(self.metrics()["hardware_receipts"], 11)
        self.sample["display"] = {}
        with self.assertRaises(db.Invalid):
            self.metrics()

    def test_object_input_does_not_change_the_motion_source(self):
        rule = binding("motion", True) | {"binding": "object_input"}
        self.sample["consumer_streams"] = [
            stream("nr", 15, rule, motion="reconstructed"), stream("nr", 6, rule, motion="nvof")]
        result = self.metrics()
        self.assertEqual((result["nr_object_input_direct"], result["nr_motion_reconstructed"]), (15, 15))
        self.assertIsNone(result["nr_motion_direct"])

    def test_discovery_binding_and_decode_are_independent_and_counted_once(self):
        self.sample["consumer_streams"] = [
            stream("guides", 99, binding("decode", True)),
            stream("sr", 1, binding("motion", False), binding("decode", True)),
            stream("sr", 10, binding("motion", True), binding("decode", True)),
            stream("sr", 4), stream("nr", 5, binding("depth", True), motion="reconstructed"),
            stream("fg", 6, binding("motion", True), motion="nvof", depth="plane")]
        self.sample["consumers"] = {"sr/discovered/discovered": 15, "nr/reconstructed/discovered": 5,
                                    "fg/nvof/plane": 6, "guides/discovered/discovered": 99}
        result = self.metrics()
        self.assertEqual((result["sr_frames"], result["sr_motion_discovered"]), (15, 15))
        self.assertEqual((result["sr_motion_direct"], result["sr_decode_direct"]), (10, 11))
        self.assertEqual((result["nr_motion_reconstructed"], result["nr_depth_direct"]), (5, 5))
        self.assertEqual((result["fg_motion_nvof"], result["fg_depth_plane"]), (6, 6))
        self.assertIsNone(result["fg_motion_direct"])
        self.assertNotIn("guides_frames", result)
        self.sample["consumers"]["sr/discovered/discovered"] += 1
        with self.assertRaises(db.Invalid):
            self.metrics()

    def test_missing_rule_is_distinct_from_observed_non_direct_reading(self):
        self.sample["consumer_streams"] = [stream("sr", 8, binding("motion", False))]
        self.assertEqual(self.metrics()["sr_motion_direct"], 0)
        self.assertIsNone(self.metrics()["sr_decode_direct"])
        self.sample["consumer_streams"][0]["rules"] = [binding("motion", True) | {"layout": "0" * 16}]
        self.assertIsNone(self.metrics()["sr_motion_direct"])
        self.sample.update(consumer_streams=None, consumers={"sr/discovered/plane": 8})
        self.assertEqual(self.metrics()["sr_depth_plane"], 8)
        self.assertIsNone(self.metrics()["sr_motion_direct"])

    def test_observer_counters_are_not_extrapolated_or_summed(self):
        self.sample["dev"] = dict(scope="inside_window", reads=3, taa_delta=dict(attempts=9, commits=8, failed=1),
                                  cpu_us=dict(evaluate=120, gate=0),
                                  audit_delta=dict(motion_checks=None, motion_deliveries=4),
                                  constants=dict(stages={"unmap": dict(calls=101, samples=2, sampled_us=7)}))
        self.sample["cameras"] = [dict(pid=3456789, observer=67890, windows=4, WindowFrames=66, GpuCopies=44)]
        m = self.metrics()
        self.assertEqual((m["dx11_attempts"], m["dx11_commits"], m["dx11_evaluate_cpu_us"]), (9, 8, 120))
        self.assertEqual((m["unmap_calls"], m["unmap_samples"], m["unmap_sampled_us"]), (101, 2, 7))
        self.assertEqual(m["camera_gpu_copies"], 44)
        self.assertIsNone(m["audit_motion_checks"])
        self.assertEqual(m["audit_motion_deliveries"], 4)
        self.sample["dev"]["scope"] = "bracketing_reads"
        self.sample["cameras"].append({"observer": 45678, "WindowFrames": 66, "GpuCopies": 44})
        m = self.metrics()
        self.assertNotIn("dx11_commits", m)
        self.assertEqual(m["bracket_dx11_commits"], 8)
        self.assertEqual(m["camera_observers"], 2)
        self.assertNotIn("camera_frames", m)

    def test_only_independently_proven_readings_inside_selected_period(self):
        proof = dict(event="proven", independently_proven=True, start=12, end=70, elapsed_ms=56, mismatch=True)
        self.raw["learning"] = dict(outcomes=[proof, proof | {"end": 80}, proof | {"start": 1},
                                             proof | {"event": "direct"}, proof | {"independently_proven": False},
                                             proof | {"elapsed_ms": 22, "mismatch": None}])
        result = self.metrics()
        self.assertEqual((result["motion_proofs"], result["motion_proof_max_ms"]), (2, 56))
        self.assertEqual((result["motion_prediction_checks"], result["motion_prediction_mismatches"]), (1, 1))

    def test_unknown_period_mixed_as_complete_and_bad_numbers_rejected(self):
        for period in (None, "", "other"):
            with self.assertRaises(db.Invalid):
                importer.extract(KIND, self.raw, period)
        self.sample["display"]["complete"] = True
        with self.assertRaises(db.Invalid):
            self.metrics()
        self.sample["display"]["complete"] = False
        for invalid in (True, -1, float("inf"), "not numeric"):
            self.sample["source"]["cadence"]["p99_ms"] = invalid
            with self.assertRaises(db.Invalid):
                self.metrics()

    def test_cli_public_projection_and_report_round_trip(self):
        self.sample["consumer_streams"] = [stream("sr", 1, binding("motion", True))]
        with tempfile.TemporaryDirectory() as folder:
            source, report = (Path(folder) / x for x in ("input.json", "report.json"))
            source.write_bytes(db.canonical(self.raw))
            cli = [sys.executable, "-B", str(Path(importer.__file__)), KIND, str(source), "--period", "exterior"]
            payload = subprocess.check_output(cli)
            for secret in (b"exterior", b"3456789", b"deadbeef", b"private", b"never export"):
                self.assertNotIn(secret, payload)
            record = dict(report_id="sample", game_id="fixture", source="nexus", date="2026-12-29",
                          game_build=None, nexus_build=None, api="dx11", route="native", settings={}, hdr=None,
                          resolution=dict(render=None, output=None), hardware=dict(gpu=None, driver=None),
                          results={k: dict(status="unknown", motion=None, depth=None) for k in ("nr", "sr", "fg")},
                          **db.parse(payload))
            report.write_bytes(db.canonical(record))
            subprocess.run([*cli, "--check-report", str(report)], check=True)
            record["metrics"]["p99_ms"] = 0
            with self.assertRaises(db.Invalid):
                importer.verify(KIND, self.raw, record, "exterior")


if __name__ == "__main__":
    unittest.main()
