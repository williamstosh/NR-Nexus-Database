"""Small synthetic game bindings, independent of the upstream source snapshots."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_re as re_games


class Snapshot:
    def __init__(self, name, files):
        self.project = "GreatDanish1026/" + name
        self.contents = {"LICENSE": "MIT License\nCopyright (c) 2026 GreatDanish", **files}
        self.files = tuple(sorted(self.contents))

    def text(self, path):
        return self.contents[path]


def fields(record):
    return {item["field"]: item for item in record["fields"]}


def main(stage):
    return f"""
        unsigned Fnv(Bytes p) {{ unsigned h=2166136261; h=(h^p[i])*16777619; }}
        match(pipeline_subobject_type::{stage}_shader, Fnv(blob.code,blob.code_size));
    """


def dx11():
    return Snapshot("RE7DLSS-DX11", {
        "src/main.cpp": main("pixel") + "\nif(dsv.handle) c.lastDsv=dsv;",
        "src/upscaler.cpp": """
            constexpr uint32_t kTaaPs=0x90abcdef, kTaaMotion=6, kTaaColor=8;
            constexpr int kJitter=51, kViewProj=4, kPrevViewProj=83;
            // constexpr int kTaaMotion = 9;
            case kTaaPs:
            resource motion=ViewResource(g.psSrv[kTaaMotion]);
            resource color=ViewResource(g.psSrv[kTaaColor]);
            resource depth=ViewResource(g.lastDsv);
            ReadCb(g.psCb[0].buffer, g.psCb[0].offset, scene, bytes);
            auto d=scene[kViewProj+i] - scene[kPrevViewProj+i];
            float JitterX(float w) { return -scene[kJitter]*w*0.5f; }
            float JitterY(float h) { return scene[kJitter+1]*h*0.5f; }
        """,
        "src/mvfix.hlsl": "float2 result=Velocity[id].xy*Scale+Offset;",
        "src/dlss.cpp": "",
        "docs/FINDINGS.md": "ps90abcdef t6 velocity rgba16snorm",
        "docs/shaders/input-ps90abcdef.asm": """
            // Velocity texture float4 2d t6 1
            // PrevHDRImage texture float4 2d t4 1
            ld_indexable(texture2d)(float,float,float,float) r7.xy, r6.xyzw, t6.yzxw
            mad r8.xy, r7.xyxx, l(0.5, -0.5, 0, 0), r1.xyxx
        """,
    })


class RenderingInputs(unittest.TestCase):
    def test_dxbc_game_load_overrides_mod_xy_and_keeps_previous_depth_separate(self):
        src = dx11()
        record, = re_games.extract(src)
        result = fields(record)
        self.assertEqual(record["match"]["shader"], {"algorithm": "fnv1a32", "hash": "90abcdef"})
        motion = result["motion"]
        self.assertEqual((motion["words"], motion["value"], motion["format"]), ([6], "srv.yz.ndc+-", 13))
        self.assertIn("ld_indexable", src.text(motion["path"]).splitlines()[motion["line"] - 1])
        self.assertEqual(result["camera"]["words"], [0, 16, 332])
        self.assertEqual(result["jitter"]["words"], [0, 204])
        self.assertEqual(result["history"]["words"], [4])
        self.assertEqual(result["depth"]["kind"], "algorithm")
        self.assertNotIn("method", result["depth"])

    def test_unrelated_load_is_not_a_decoder(self):
        src = dx11()
        path = "docs/shaders/input-ps90abcdef.asm"
        src.contents[path] = src.text(path).replace("t6.yzxw", "t7.yzxw")
        result = fields(re_games.extract(src)[0])
        self.assertEqual((result["motion"]["value"], result["motion"]["words"]), ("srv", [6]))
        self.assertEqual(result["color"]["words"], [8])
        self.assertEqual(result["history"]["words"], [4])

    def test_hash_implementation_change_does_not_publish_a_false_identity(self):
        src = dx11()
        src.contents["src/main.cpp"] = src.text("src/main.cpp").replace("2166136261", "1")
        item, = re_games.extract(src)
        self.assertFalse(item["fields"])
        self.assertNotIn("shader", item["match"])

    def test_shared_layout_does_not_apply_to_a_different_shader_or_slot(self):
        src = dx11()
        src.project = "GreatDanish1026/RE3DLSS-DX11"
        src.contents["docs/FINDINGS.md"] = "psddfad309 t1 depth / t2 colour / t3 history / t4 velocity"
        source = "src/upscaler.cpp"
        constants = src.text(source).replace("0x90abcdef", "0xddfad309").replace(
            "kTaaMotion=6, kTaaColor=8", "kTaaDepth=1, kTaaMotion=4, kTaaColor=2")
        src.contents[source] = constants
        self.assertEqual(fields(re_games.extract(src)[0])["motion"]["value"], "srv.yz.ndc+-")
        for different in (constants.replace("0xddfad309", "0xaa"), constants.replace("kTaaMotion=4", "kTaaMotion=3")):
            src.contents[source] = different
            self.assertEqual(fields(re_games.extract(src)[0])["motion"]["value"], "srv")

    def test_disabled_ray_tracing_template_does_not_claim_a_pass(self):
        src = Snapshot("DMC5DLSS", {
            "src/main.cpp": main("compute"),
            "src/upscaler.cpp": """
                constexpr bool kRayTracing=false;
                constexpr uint32_t kRtUpscale=0x1, kUpBase=4, kUpNormal=7;
                if(id == kRtUpscale) {
                    g_rt.base=ComputeView(dev,s.compute,kUpBase,false);
                    g_rt.normal=ComputeView(dev,s.compute,kUpNormal,false);
                }
            """,
        })
        self.assertFalse(re_games.extract(src)[0]["fields"])
        src.contents["src/upscaler.cpp"] = src.text("src/upscaler.cpp").replace("=false;", "=true;")
        self.assertEqual(re_games.extract(src)[0]["id"], "rt-upscale")

    def test_dxil_follows_the_handle_and_reprojection_signs(self):
        path = "docs/shaders/example.txt"
        listing = """
            ; Velocity texture f32 2d T8 t8 1
            %2 = call @dx.op.createHandle(i32 57, i8 0, i32 4, i32 8, i1 false)
            %19 = call @dx.op.textureLoad.f32(i32 66, %dx.types.Handle %2, i32 0)
            %24 = extractvalue %dx.types.ResRet.f32 %19, 0
            %31 = extractvalue %dx.types.ResRet.f32 %19, 1
            %38 = fmul fast float %24, 5.000e-01
            %39 = fmul fast float %31, 5.000e-01
            %40 = fadd fast float %12, %38
            %41 = fsub fast float %13, %39
        """
        def decode(text):
            shader = re_games._File(Snapshot("RE2DLSS", {path: text}), path)
            return re_games._motion_load(shader, 8)

        self.assertEqual(decode(listing), ("xy", (path, 4)))
        self.assertIsNone(decode(listing.replace("Handle %2,", "Handle %7,")))
        self.assertIsNone(decode(listing.replace("fsub", "fadd")))

    def test_fsr_chain_writes_are_distinct_from_luminance_input(self):
        src = Snapshot("RE4DLSS", {
            "src/main.cpp": main("compute"),
            "src/upscaler.cpp": """
                constexpr uint32_t kDepthCs=0x44, kLumaCs=0x55;
                if(range.dx_register_space != 0) continue;
                case kDepthCs: s->chain.depth = ComputeView(cl->get_device(),s->compute,3,true);
                case kLumaCs: s->chain.color = ComputeView(cl->get_device(),s->compute,5,false);
                // case kDepthCs: s->chain.depth = ComputeView(cl->get_device(),s->compute,2,true);
            """,
            "docs/FINDINGS.md": "",
        })
        depth, color = re_games.extract(src)
        self.assertEqual(fields(depth)["depth"]["method"], "shader.uav")
        self.assertEqual(fields(depth)["pass"]["words"], [3])
        self.assertEqual(fields(color)["color"]["method"], "shader.srv")
        self.assertEqual(fields(color)["color"]["words"], [5])
        self.assertNotIn("pass", fields(color))

    def test_single_reconstruct_dispatch_keeps_original_inputs_and_byte_offsets(self):
        src = Snapshot("RE4DLSS", {
            "src/main.cpp": main("compute"),
            "src/upscaler.cpp": "if (range.dx_register_space != 0) skip();",
            "docs/FINDINGS.md": "| reconstruct and dilate | cs2222aaa1 |",
            "docs/shaders/cs2222aaa1.txt": """
                ; cbuffer cbFSR2
                ; {
                ;   int2 iRenderSize; Offset: 16
                ;   int2 iDisplaySize; Offset: 24
                ;   float2 fJitter; Offset: 48
                ; }
                ; cbuffer other
                ; {
                ;   float2 fJitter; Offset: 92
                ; }
                ; cbFSR2 cbuffer NA NA CB0 cb0 1
                ; r_motion_vectors texture f32 2d T0 t3 1
                ; r_depth texture f32 2d T1 t5 1
                ; rw_dilatedDepth UAV f32 2d U0 u0 1
            """,
        })
        record, = re_games.extract(src)
        result = fields(record)
        self.assertEqual(result["dimensions"]["words"], [0, 16])
        self.assertEqual(result["dimensions"]["detail"]["display_offset"], 24)
        self.assertEqual(result["jitter"]["words"], [0, 48])
        self.assertEqual(result["motion"]["words"], [3])
        self.assertEqual(result["motion"]["value"], "srv.xy.uv++")
        self.assertEqual(result["depth"]["words"], [5])
        self.assertEqual(result["depth"]["method"], "shader.srv")
        self.assertNotIn("reset", result)

    def test_scene_depth_belongs_only_to_the_other_draw(self):
        src = dx11()
        src.contents["src/main.cpp"] += "\nSaveBytecode(kind,id,d.code,d.code_size);"
        src.contents["docs/shaders/psab000123.asm"] = """
            // cbuffer SceneInfo
            // {
            //   float4 projElement[2]; Offset: 64
            //   float2 screenSize; Offset: 132
            // }
            // SceneInfo cbuffer NA NA cb0 1
            // ReadonlyDepth texture float 2d t6 1
        """
        src.files = tuple(sorted(src.contents))
        taa, other = re_games.extract(src)
        self.assertEqual(fields(taa)["depth"]["kind"], "algorithm")
        self.assertEqual(other["match"]["shader"]["hash"], "ab000123")
        self.assertEqual(fields(other)["depth"]["words"], [6])
        self.assertEqual(fields(other)["dimensions"]["words"], [0, 132])
        self.assertEqual(fields(other)["jitter"]["words"], [0, 72])
        self.assertNotIn("motion", fields(other))

    def test_camera_root_parameter_is_not_a_shader_register(self):
        src = Snapshot("MetroExodusRR", {
            "src/main.cpp": main("compute"),
            "src/ngx.cpp": "", "src/rr.cpp": "",
            "src/rt.cpp": """
                {{0x11111111, 0x22222222}, "gi-prep", false},
                if (range.dx_register_space != 0) continue;
                GuideSource kFromPrep = {"t2", "t3", "t6", "t9", 8};
                RunGuides(cl, st, m, kFromPrep);
                ReadCb(dev, st, 3, src.cameraReg * 16, c, 40);
                float* P=c+24;
            """,
        })
        record, = re_games.extract(src)
        result = fields(record)
        self.assertEqual(len(record["match"]["shaders"]), 2)
        self.assertEqual(result["depth"]["words"], [9])
        self.assertEqual(result["camera"]["detail"]["root_parameter"], 3)
        self.assertNotIn("words", result["camera"])
        self.assertEqual(result["camera"]["kind"], "algorithm")

    def test_callback_parameters_remain_local_to_each_api(self):
        src = Snapshot("RDR2FG", {
            "src/framegen.cpp": "", "src/vkprobe.cpp": "",
            "src/ngx.cpp": """
                void D_Evaluate() {
                    if (NVSDK_NGX_SUCCEED(r) && feature == NVSDK_NGX_Feature_SuperSampling) {
                        Get(p, NVSDK_NGX_Parameter_Depth, &z);
                        rd::FrameGenOnDlss();
                    }
                }
                void D_VkEvaluate() {
                    if (NVSDK_NGX_SUCCEED(r) && FromGame(_ReturnAddress())) {
                        Get(p, NVSDK_NGX_Parameter_MotionVectors, &velocity);
                        rd::VkFgOnDlss();
                    }
                }
            """,
        })
        dx, vk = re_games.extract(src)
        self.assertEqual((dx["api"], list(fields(dx))), ("dx12", ["depth"]))
        self.assertEqual((vk["api"], list(fields(vk))), ("vulkan", ["motion"]))

    def test_ctab_name_does_not_invent_a_fixed_register(self):
        src = Snapshot("RE6DLSS", {
            "src/main.cpp": "check(device_api::d3d9); version=0x9100;",
            "src/objects.inl": """
                ParseCtab(code, cs);
                if(c.set==2 && c.cnt>=4 && c.name=="fViewProj") choose(c.reg);
                LooksLikeViewProj(vp);
            """,
            "src/jitter.inl": "", "src/roundtrip.inl": "", "src/helper.cpp": "",
        })
        records = re_games.extract(src)
        self.assertEqual({r["api"] for r in records}, {"dx9", "dx9ex"})
        for item in records:
            self.assertEqual(item["match"]["stage"], "vs")
            self.assertEqual(item["match"]["ctab"], "fViewProj")
            field = fields(item)["camera"]
            self.assertEqual((field["method"], field["value"]), ("shader.ctab", "fViewProj"))
            self.assertNotIn("words", field)

    def test_license_change_requires_review(self):
        src = dx11()
        src.contents["LICENSE"] = "Terms changed"
        with self.assertRaisesRegex(ValueError, "review license"):
            re_games.extract(src)


if __name__ == "__main__":
    unittest.main()
