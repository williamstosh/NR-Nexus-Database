"""Self-contained declarations for the reprojection adapters, without upstream data."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_reprojection as adapters


class Source:
    def __init__(self, files, project="example/fixture"):
        self.project = project
        self.data = {"LICENSE": "MIT License", **files}
        self.files = tuple(self.data)

    def text(self, path):
        return self.data[path]


def fake_mhw():
    # Declare different rectangle names, scales, and depth sense. The motion
    # symbol in the second pass is inactive and cannot supply that pass.
    rect = ", ".join(f'GetUI(p, "Grid.{k}")' for k in ("A", "B", "C", "D"))
    shim = [f"Rect r{{{rect}}};", "DirectX 11 is not supported"]
    for entry, resources in (("Taa", ("Color", "Output", "Depth", "MotionVectors")),
                             ("SceneResolve", ("Color", "Output"))):
        shim.append(f"NVSDK_NGX_Result EvaluateAt{entry}(test_frame) {{")
        shim.append("case_if(f.api != Api::D3D12)")
        shim += [f"read(GetResource12(p, NVSDK_NGX_Parameter_{key}))" for key in resources]
        shim.append("fake_viewport(RectFrom(p, colorInfo))")
        if entry == "Taa":
            shim += ["remember(game::JitterForOutput(output))", "else if (jitter && jitter->cut) test_cut()"]
        else:
            shim.append("// excluded GetResource12(p, NVSDK_NGX_Parameter_MotionVectors)")
        shim.append("}")
    tune = ["kDepthInverted = false"]
    for key, x, y in (("Jitter", -3, 5), ("Motion", 6, -7)):
        tune.extend([f"k{key}ScaleX = {x}.0f", f"k{key}ScaleY = {y}.0f"])
    return Source({
        "LICENSE": "BSD 2-Clause License",
        "src/ngx_shim.cpp": "\n".join(shim),
        "src/tuning.h": "\n".join(tune),
        "src/game.cpp": "fake ReadShot(uint8_t* camera)\nslot=(*sharpen ? *frame + 1 : *frame) % 3",
        "src/fsr_context.cpp": "\n".join(
            f"d.{name}=ffxApiGetResourceDX12(params.{source}, dummy)"
            for name, source in (("motionVectors", "motion"), ("depth", "depth"))),
    }, "kooten111/MHW-FSR")


def fake_feed(define=6):
    branches = []
    for slot, source in ((6, "First::Grid"), (3, "Second::Velocity"), (0, "DefaultField")):
        branches.append(("#if" if slot == 6 else "#elif") + f" AMDNR_MV_PROVIDER == {slot}" if slot else "#else")
        branches.append(f"sampler sAMDNR_Provider {{ Texture = {source}; }};")
    branches.extend(["#endif", "fake_path(puv=uv + mv)", "return tex2Dlod(sAMDNR_Provider, coord) * MV_SIGN",
                     "depth = ReShade::GetLinearizedDepth(uv)", "texture AMDNR_MV { Format = RG16F; }",
                     "texture AMDNR_Depth { Format = R32F; }"])
    table = ["kMvProviders[] = {"]
    for name, index in (("Blue", define), ("Green", 0), ("Alias", 0)):
        table.append(f'{{ "{name}.fx", "test_{name}", {index} }},')
    table.append("};")
    adoption = ['if (provider && !haveGameMotion && !g.feedMotionZero) signal();',
                'if (ticked && !haveGameDepth) note();']
    adoption.extend(f'FeedTexture("AMDNR_{name}", g.guide{key})'
                    for name, key in (("MV", "Motion"), ("Depth", "Depth")))
    return adapters.Repo(Source({
        "core/transport/d3d11/D3D11Transport.inc": "check(AdoptFeedEffect())",
        "core/addon/feed_provider.inc": "\n".join(table),
        "core/addon/neural.cpp": "\n".join(adoption),
        "effects/AMD_Neural_Feed.fx": "\n".join(branches),
    }), "MIT")


class ReprojectionTests(unittest.TestCase):
    def test_native_and_late_resolve_do_not_share_guides(self):
        src = fake_mhw()
        records = {x["id"]: x for x in adapters.extract(src)}
        native = {f["field"]: f for f in records["taa"]["fields"]}
        self.assertEqual(native["motion"]["detail"]["fsr_scale"], [6, -7])
        self.assertFalse(native["depth"]["detail"]["inverted"])
        self.assertEqual(native["jitter"]["detail"]["scale_before_render_scale"], [-3, 5])
        self.assertEqual(native["dimensions"]["detail"]["parameters"][-1], "Grid.D")
        marker = native["motion"]
        self.assertIn("MotionVectors", src.text(marker["path"]).splitlines()[marker["line"] - 1])
        late = records["scene-resolve"]
        self.assertEqual({x["field"] for x in late["fields"]}, {"color", "sr", "dimensions"})
        self.assertEqual(records["dx11-unsupported"]["fields"][0]["kind"], "blocked")

    def test_different_pass_cannot_supply_missing_resource(self):
        src = fake_mhw()
        path = "src/ngx_shim.cpp"
        src.data[path] = src.data[path].replace("Parameter_MotionVectors", "Parameter_Missing", 1)
        src.data[path] += "\nGetResource12(p, NVSDK_NGX_Parameter_MotionVectors)"
        with self.assertRaisesRegex(ValueError, "ngx_shim.cpp.*MotionVectors"):
            adapters.extract(src)

    def test_provider_branches_and_aliases(self):
        records = {x["id"]: x for x in adapters._feed(fake_feed(), {"name": "fixture"})}
        self.assertEqual(records["feed-depth"]["fields"][0]["field"], "depth")
        for key in ("green", "alias"):
            field = records["feed-" + key]["fields"][0]
            self.assertEqual(field["detail"]["sampler_source"], "DefaultField")
        self.assertEqual(records["feed-blue"]["fields"][0]["detail"]["sampler_source"], "First::Grid")

    def test_unmatched_sampler_reports_which_provider(self):
        with self.assertRaisesRegex(ValueError, r"no sampler for Blue\.fx"):
            list(adapters._feed(fake_feed(9), {"name": "fixture"}))

    def test_motion_candidates_are_not_game_shader_bindings(self):
        fixture = Source({
            "core/shared/guide_choice.h": """
constexpr int kGuideFloor = 192;
inline bool LooksLikeMotion(test) {
    // d.Format != DXGI_FORMAT_OLD
    return d.Format != DXGI_FORMAT_A && d.Format != DXGI_FORMAT_B;
}""",
            "core/shared/d3d11_guides.h": "\n".join([
                "record(depthTally, native, d)", "guides::LooksLikeMotion(d, screenW, screenH)",
                "record(motionTally, native, d)"]),
        })
        _, motion = adapters._guide_fields(adapters.Repo(fixture, "MIT"))
        self.assertEqual(motion["kind"], "algorithm")
        self.assertEqual(motion["detail"]["formats"], ["A", "B"])
        self.assertEqual(motion["detail"]["minimum_extent"], 192)
        self.assertNotIn("method", motion)

    def test_inactive_apis_and_unrecognized_license(self):
        repo = adapters.Repo(Source({"probe.cpp": "/* device_api::d3d11 */\ndevice_api::opengl"}), "MIT")
        self.assertEqual(adapters._apis(repo, "probe.cpp"), ["opengl"])
        with self.assertRaisesRegex(ValueError, "LICENSE"):
            adapters.Repo(Source({}), "BSD-2-Clause")


if __name__ == "__main__":
    unittest.main()
