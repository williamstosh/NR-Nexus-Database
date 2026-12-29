"""Coverage annotations must not convert inference into a static binding."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from community_mfg import DASH, PORT
from research_algorithms import equivalent


def row(name, api="dx12", **match):
    return {"id": name, "api": api, "match": match}


def field(role, value, **detail):
    return {"field": role, "value": value, "kind": "algorithm", "detail": detail}


def binding(role, slot, **detail):
    return field(role, "srv", **detail) | {"kind": "binding", "method": "shader.srv", "words": [slot]}


class AlgorithmCoverage(unittest.TestCase):
    def test_dunia_roles_require_the_matching_pixel_layout(self):
        scene = row("dunia-temporal", "dx11", stage="ps", **{"pass": "temporal"})
        for slot, (role, expected) in enumerate((("motion", "current_motion"), ("history", "prior_motion"),
                                                 ("color", "picture"))):
            item = binding(role, slot)
            item["detail"]["role"] = expected
            self.assertIn("TemporalPartner", equivalent(DASH, scene, item))
            self.assertIsNone(equivalent(DASH, scene, item | {"words": [(slot + 1) % 3]}))
            self.assertIsNone(equivalent(PORT, scene, item))
        self.assertIsNone(equivalent(DASH, scene | {"api": "dx12"}, item))

    def test_fsr2_offsets_are_layout_specific(self):
        scene = row("fsr2-21", layout=21, **{"pass": "fsr2"})
        item = field("jitter", "pixels++", group="jitter", reference="matched-constants", byte_offset=64)
        item["kind"] = "binding"
        self.assertIn("ReadFsr2", equivalent(DASH, scene, item))
        item["detail"]["byte_offset"] = 40
        self.assertIsNone(equivalent(DASH, scene, item))
        self.assertIn("ReadFsr2", equivalent(DASH, row("fsr2-20", layout=20, **{"pass": "fsr2"}), item))

    def test_scope_and_dynamic_behavior(self):
        scene = row("motion-fit", **{"pass": "motion-fit"})
        item = field("motion_layers", "two-elections-and-neighborhood-cost")
        self.assertIn("pictureLayers", equivalent(DASH, scene, item))
        self.assertIsNone(equivalent(DASH, scene | {"api": "dx11"}, item))
        self.assertIsNone(equivalent(DASH, scene, item | {"kind": "hint"}))
        self.assertIsNone(equivalent(DASH, scene, item | {"kind": "blocked"}))
        self.assertIsNone(equivalent(DASH, row("dynamic-resolution", None), field("resize_schedule", "asymmetric-windows")))
        self.assertIsNone(equivalent(PORT, row("port-motion-fromsoftware", None), field("motion", "audit-seed")))

    def test_sdk_call_parameter_requires_the_right_backend(self):
        item = field("motion", "velocity", interface="XeSS", scope="call-parameter") | {"kind": "binding"}
        for api in ("dx12", "vulkan", "dx11"):
            scene = row("input-" + api + "-xess", api, interface="XeSS", **{"pass": "upscale"})
            self.assertEqual(bool(equivalent(DASH, scene, item)), api != "dx11")
            self.assertIsNone(equivalent(DASH, scene, item | {"value": "motionVectors"}))

    def test_conventions_are_specific_to_the_observed_units(self):
        unity = "cdozdil/UnityUpscalerBridge"
        scene = row("example")
        item = field("motion", "negative-render-extent-on-both-axes", input_units="uv", scale_signs=[-1, -1])
        self.assertIn("inverse UV", equivalent(unity, scene, item))
        item["detail"]["scale_signs"] = [-1, 1]
        self.assertIsNone(equivalent(unity, scene, item))
        luma = "Filoppi/Luma-Framework"
        scene["api"] = "dx11"
        item = field("motion", "ue-packed-velocity", bias_fraction=[32767, 65535], divisor=0.2495,
                     channels="xy", extent_scale=[-0.5, 0.5], validity="positive x")
        self.assertIn("SceneCameraMotion", equivalent(luma, scene, item))
        item["detail"]["channels"] = "yz"
        self.assertIsNone(equivalent(luma, scene, item))

    def test_unsigned_temporal_and_redraw_routes_are_dynamic(self):
        ps = row("catalyst-taa", "dx11", stage="ps", hdr_rtv=1, hdr_srv=3, hdr_formats=[10, 26], **{"pass": "taa"})
        catalyst = "eonflux7/catalyst-clarity"
        self.assertIn("candidates", equivalent(catalyst, ps, binding("motion", 1)))
        self.assertIsNone(equivalent(catalyst, ps, binding("motion", 0)))
        self.assertIsNone(equivalent(catalyst, ps, field("jitter", "engine-phase-table")))
        final = row("styx2-final", "dx11", stage="ps", target="backbuffer", **{"pass": "final-upscale"})
        result = equivalent("MasterBerkay/styx2-upscaler", final, binding("hudless", 0))
        self.assertIn("dynamic", result)
        self.assertNotIn("t0", result)


if __name__ == "__main__":
    unittest.main()
