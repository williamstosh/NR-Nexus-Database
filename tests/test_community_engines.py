"""Synthetic rendering declarations only. Public snapshots are replayed separately."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog
import community_engines as engines


class Snapshot:
    project = "eonflux7/catalyst-clarity"

    def __init__(self, files):
        self.content = {"LICENSE": "MIT License\nCopyright (c) 2026 Example", **files}
        self.files = tuple(self.content)

    def text(self, name):
        return self.content[name]


def catalyst():
    # Deliberately use different slots, offsets and signs from the real game.
    names = {"SrvColour": 2, "SrvVelocity": 6, "SrvDepth": 4, "SrvRvHistory": 1,
             "SrvRvMask": 5, "RtvHistory": 4, "RtvOutput": 3, "RtvRvMask": 1, "RtvRvHistory": 2}
    slots = "\n".join(f"const int k{key} = {value};" for key, value in names.items())
    resources = {4: "depthTexture", 6: "velocityTexture", 2: "inputTexture0", 7: "historyInputTexture0"}
    table = [f"| PS t{slot} | @g_{name}@ |" for slot, name in resources.items()]
    table += ["@viewConstants@ cbuffer (512 B)", "dispatches a compute shader @OtherPass@"]
    table += [f"| {index * 64} | @{name}@ |" for index, name in enumerate(
        ["viewMatrix", "projMatrix", "viewProjMatrix", "crViewProjMatrix", "prevViewProjMatrix", "cameraPos"])]
    return Snapshot({
        "src/renderer/taa.cpp": slots + """
            PSGetShaderResources(0,kSrvSlots,inputs);
            OMGetRenderTargets(kRtvSlots,outputs,depth);
            bool choose = is_hdr(snap.srv[kSrvColour]) && is_hdr(snap.rtv[kRtvOutput]);
            bool pair = t.format==DXGI_FORMAT_R11G11B10_FLOAT || t.format==DXGI_FORMAT_R16G16B16A16_FLOAT;
        """,
        "src/renderer/dlss_pass.cpp": slots + """
            copy_depth(ctx, srvs[kSrvDepth],target);
            srvs[kSrvVelocity]->GetResource(&vector);
            view_size(srvs[kSrvColour], &width, &height);
            Apply(kRtvOutput, kRtvHistory, viewport.Width, viewport.Height);
            in.mv_scale_x = mv_sign_x * 0.5f * render_w;
            in.mv_scale_y = mv_sign_y * 0.5f * render_h;
            bool reset = g_reset || recreated || frame_index != g_last_frame + 1;
            UINT render_w = static_cast<UINT>(viewport.Width);
        """,
        "src/renderer/dlss_pass.h": "mv_sign_x=1; mv_sign_y=-1; jitter_sign_x=1; jitter_sign_y=1; jitter_frame_offset=2;",
        "src/renderer/jitter.cpp": "entry = begin + 2 * (frame_index%s.count);",
        "src/upscaler/dlss.cpp": "Set(Feature_Flags_DepthInverted,Feature_Flags_MVLowRes);",
        "docs/taa.md": "\n".join(table).replace("@", chr(96)),
    })


class EngineReaders(unittest.TestCase):
    def test_grb_combines_the_live_projection_and_eye_in_one_range(self):
        site = engines.Site("src/camera.cpp", 1, ())
        pair = engines.binding(site, "camera", 3, value="vp-prev-column-jittered", offsets=[320, 128], projection=256)
        basis = engines.binding(site, "camera", 3, value="camera-basis", offsets=[48, 64, 80])
        self.assertEqual(engines._grb_projection(pair, basis)["words"], [3, 320, 128, 256, 48])
        self.assertEqual(pair["words"], [3, 320, 128])
        basis["words"][0] = 7
        with self.assertRaises(catalog.Invalid):
            engines._grb_projection(pair, basis)

    def test_bindings_and_independent_backend(self):
        src = catalyst()
        pixel, compute = engines.extract(src)
        catalog.public([pixel, compute])
        self.assertEqual(pixel["match"]["hdr_srv"], 2)
        self.assertEqual(pixel["match"]["hdr_rtv"], 3)
        values = {item["field"]: item for item in pixel["fields"] if item["kind"] == "binding"}
        self.assertEqual(values["motion"]["words"], [6])
        self.assertEqual(values["motion"]["format"], 0)
        self.assertEqual(values["depth"]["words"], [4])
        self.assertEqual(values["pass"]["method"], "shader.output")
        self.assertEqual(values["history"]["words"], [7])
        decode = next(f for f in pixel["fields"] if f["field"] == "motion" and f["kind"] == "algorithm")
        self.assertEqual(decode["detail"]["ndc_to_uv"], [0.5, -0.5])
        self.assertEqual(compute["fields"][0]["kind"], "blocked")
        self.assertEqual(compute["match"]["shader_label"], "OtherPass")
        for row in (pixel, compute):
            for field in row["fields"]:
                self.assertIn(field["path"], row["paths"])
                self.assertTrue(src.text(field["path"]).splitlines()[field["line"] - 1].strip())

    def test_disagreeing_capture_and_changed_license(self):
        src = catalyst()
        src.content["docs/taa.md"] = src.content["docs/taa.md"].replace("PS t6", "PS t3")
        with self.assertRaisesRegex(catalog.Invalid, "motion slot"):
            engines.extract(src)
        src = catalyst()
        src.content["LICENSE"] = "All rights reserved"
        with self.assertRaisesRegex(catalog.Invalid, "license"):
            engines.extract(src)
        src = catalyst()
        src.content["src/renderer/taa.cpp"] += "\n// SPDX-License-Identifier: Other"
        with self.assertRaisesRegex(catalog.Invalid, "license"):
            engines.extract(src)

    def test_packed_members_and_gpu_registers(self):
        offsets, width = engines._packed("float first[4]; uint32_t size[2],flag; float jitter[2];")
        self.assertEqual((offsets["jitter"], width), (28, 36))
        offsets, width = engines._packed("float4 reserve[5]; float4 projection[4];", True)
        self.assertEqual((offsets["projection"], width), (80, 144))
        for invalid in ["float4 unaligned;", "float x; float x;", "unsigned char a;"]:
            with self.assertRaises(catalog.Invalid):
                engines._packed(invalid)

    def test_select_only_active_function_and_preserve_lines(self):
        src = Snapshot({"a.cpp": """void log(){ item=3; }
            // item=11;
            bool render() {
                if (run) { item=8; }
                const char* skip="item=3; }";
                /* item=9; */
            }
            void after(){ item=4; }
        """})
        code = engines.File(src, "a.cpp")
        site = code.one(r"item=(\d+)", scope="render")
        self.assertEqual((site.integer(), site.line), (8, 4))
        with self.assertRaisesRegex(catalog.Invalid, "found 3"):
            code.one(r"item=(\d+)")
        with self.assertRaisesRegex(catalog.Invalid, "missing function"):
            code.one(r"item", scope="absent")

    def test_short_hash_follows_active_indices(self):
        shader = """auto stage=pipeline_subobject_type::pixel_shader;
            h=1469598103934665603ull;
            for(unsigned b=0;b<d->code_size;++b)
                h=(h ^ ((unsigned char*)d->code)[b])*1099511628211ull;
            auto ps=PsHash(g_ps);
            int kTaaShaders[]={0xA,0x3,0xDEADull,};
            if(ps!=kTaaShaders[2] && ps!=kTaaShaders[0]) return;
        """
        def parse(text):
            return engines._styx_shaders(engines.File(Snapshot({"s.cpp": text}), "s.cpp"))

        self.assertEqual(parse(shader), [{"algorithm": "fnv1a64-short", "hash": f"{h:016x}"} for h in (0xDEAD, 10)])
        for invalid in (shader.replace("5603ull", "56037ull"), shader.replace("[2]", "[3]"),
                        shader.replace("0x3", "unknown")):
            with self.assertRaises(catalog.Invalid):
                parse(invalid)

    def test_shader_name_normalization(self):
        code = engines.File(Snapshot({"id.cpp": r"""
            // if (Contains(ps, "inactive")) return Pass::kUi;
            if (Contains(ps, "\\Output\\Overlay")) return Pass::kUi;
            if (Contains(vs, "Other")) return Pass::kGeo;
        """}), "id.cpp")
        self.assertEqual(engines._marker(code, "Ui")["shader_markers"], ["Output/Overlay"])
        self.assertEqual(engines._marker(code, "Geo", "vs")["stage"], "vs")
        with self.assertRaises(catalog.Invalid):
            engines._marker(code, "Geo")


if __name__ == "__main__":
    unittest.main()
