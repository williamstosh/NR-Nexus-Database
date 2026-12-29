"""Synthetic layouts for the independently verifiable parts of converted depth."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_danish as danish
import community_engines as engines
import community_luma as luma
from research_readers import supported


class Source:
    project = "test/linear-depth"

    def __init__(self, files):
        self.files = files

    def text(self, path):
        return self.files[path]

    def file(self, path):
        return engines.File(self, path)


class DepthEvidence(unittest.TestCase):
    def test_focus_comparisons_have_their_own_layout_and_no_projection_scale(self):
        path = "src/games/demo/tone/0x12345678.ps_5_0.hlsl"
        common = "src/games/demo/common.hlsli"
        cb = "src/games/demo/include/CBuffer_CPostFxHDRBloomEffectsParameterProvider.hlsl"
        source = Source({
            common: '#include "./include/CBuffer_CPostFxHDRBloomEffectsParameterProvider.hlsl"',
            cb: """cbuffer CPostFxHDRBloomEffectsParameterProvider : register(b2) {
                float4 FocusDistances : packoffset(c3);
                float FocusPlane : packoffset(c7.y);
                float NearPlane : packoffset(c8);
            }""",
            path: """#include "../common.hlsli"
                Texture2D<float> LinearDepthSampler : register(t9);
                q.x = LinearDepthSampler.SampleLevel(PointClamp_s, uv.xy, 0).x;
                a = q.xx * FocusDistances.xz + FocusDistances.yw;
                b = q.x < FocusPlane;
                // y = -NearPlane + q.x;""",
        })
        links = []
        field, = danish.reno_inputs(danish.Reader(source), path, danish._shader_code(source.text(path)), links)
        self.assertEqual(links, [common, cb])
        self.assertEqual(field["words"], [9])
        info = field["detail"]
        self.assertEqual((info["channels"], info["focus_cbv"]), ("x", 2))
        self.assertEqual(info["focus_offsets_bytes"], {"FocusDistances": 48, "FocusPlane": 116})
        self.assertNotIn("scale", info)
        source.files[path] = source.text(path).replace("a = q.xx", "q.x = other; a = q.xx")
        other, = danish.reno_inputs(danish.Reader(source), path, danish._shader_code(source.text(path)))
        self.assertNotIn("focus_cbv", other["detail"])

    def test_depth_name_without_sample_evidence_has_no_channel(self):
        text = "Texture2D<float2> LinearDepthSampler : register(t3);\nreturn LinearDepthSampler.Load(i).y;"
        reader = danish.Reader(Source({"test": text}))
        field, = danish.reno_inputs(reader, "test", text)
        self.assertNotIn("channels", field["detail"])

    def test_ray_normalization_distinguishes_view_z_from_a_multiplier(self):
        source = Source({"test": """
            cbuffer Globals : register(b4) { float2 g_vRenderRes : packoffset(c12.z); }
            Texture2D<float4> g_sLinearDepthBufferTex : register(t5);
            float3 viewRay : TEXCOORD0;
            float2 uv = svPos.xy / g_vRenderRes;
            float depth = g_sLinearDepthBufferTex.Sample(g_sLinearDepthBuffer, uv).x;
            float3 p = depth * viewRay / viewRay.z;"""})
        depth, size, recipe = danish._aw_depth(danish.Reader(source), "test", "spotlight")
        self.assertEqual((depth["value"], depth["words"], size["words"]), ("srv.x.linear", [5], [4, 200]))
        self.assertEqual(recipe["kind"], "algorithm")
        match = {"scope": "shader", "stage": "ps", "shader": {"algorithm": "crc32", "hash": "00000001"}}
        self.assertFalse(supported("dx12", match, depth))
        self.assertTrue(supported("dx12", match, size))
        source.files["test"] = source.text("test").replace("/ viewRay.z", "")
        with self.assertRaises(ValueError):
            danish._aw_depth(danish.Reader(source), "test", "spotlight")

    def test_shadow_globals_are_not_an_observed_camera(self):
        matrices = "".join(f"row_major float4x4 g_m{k};" for k in
                           ("WorldToView", "ViewToWorld", "ViewToClip", "ClipToView", "WorldToClip", "ClipToWorld"))
        source = Source({"test": "cbuffer Globals : register(b3) {" + matrices + """
            float4 g_vViewPoint; float g_fInvNear; float g_fFar;
            float2 g_vScreenRes; float2 g_vInvScreenRes; float2 g_vRenderRes; }
            Texture2D<float> g_sLinearDepthBufferTex : register(t2);
            float4 viewRay : TEXCOORD0;
            float2 uv = svPos.xy / g_vRenderRes;
            float depth = g_sLinearDepthBufferTex.Sample(g_sLinearDepthBuffer, uv);
            float3 viewPos = (depth * viewRay.xyz) * g_fInvNear;"""})
        depth, size, recipe = danish._aw_depth(danish.Reader(source), "test", "shadow")
        self.assertEqual(depth["detail"]["units"], "ray-multiplier")
        self.assertEqual((recipe["detail"]["inverse_near_offset"], size["words"]), (400, [3, 424]))
        self.assertEqual(recipe["kind"], "algorithm")
        source.files["test"] = source.text("test").replace("float4 g_vViewPoint", "float4 extra; float4 g_vViewPoint")
        with self.assertRaises(ValueError):
            danish._aw_depth(danish.Reader(source), "test", "shadow")

    def test_reciprocal_depth_is_scoped_to_the_redirected_view(self):
        source = Source({
            "host": """void SsrWaterDraw() {
                if (BoundResource(cmd_list, shader_stage::pixel, 7).handle != g_ssr_linear.load()) return;
                RedirectShaderResource(cmd_list, shader_stage::pixel, 7, g_water_ssr.LinearDepthSrv());
            }
            out->depth_scale = proj[10]; out->depth_bias = proj[11];
            depth_scale = g_scene.depth_scale; depth_bias = g_scene.depth_bias;
            if (depth_bias > 0.0f) { float depth_param[2] = {depth_scale, 1.0f / depth_bias};
            g_water_ssr.ConvertDepth(cmd, ptr(full), depth_param); g_ssr_linear = linear.handle; }""",
            "water_ssr.cpp": """kLinearDepthFormat = DXGI_FORMAT_R16_FLOAT;
                sv.Format = kLinearDepthFormat; device->CreateShaderResourceView(set.linear_depth, &sv, h);
                pso.RTVFormats[0] = kLinearDepthFormat; auto args = {depth_param[0], depth_param[1]};""",
            "water_ssr.hlsl": """float linear_depth : SV_Target;
                float d = 0; if (all(p < g_Share)) {""" + "d = max(d, g_Depth.Load(i));" * 3 + """
                } o.linear_depth = -(g_DepthParam.y * (g_DepthParam.x - d)); o.depth = d;""",
        })
        fields, _ = engines._water_depth(source, source.file("host"), 2, 64)
        binding, projection, formula = fields
        self.assertEqual((binding["words"], binding["format"]), ([7], 0))
        self.assertEqual(binding["detail"]["replacement_format"], 54)
        self.assertEqual(projection["detail"]["scale_offset_bytes"], 104)
        self.assertEqual(projection["detail"]["bias_offset_bytes"], 108)
        self.assertEqual(formula["detail"]["decode"], "sample * bias + scale")
        source.files["host"] = source.text("host").replace("7, g_water", "9, g_water")
        with self.assertRaises(ValueError):
            engines._water_depth(source, source.file("host"), 2, 64)

    def test_float2_and_device_z_keep_separate_outputs(self):
        main = luma.File("main.cpp", """
            auto linear_resource = game_device_data.scene_linear_depth_resource.get();
            if (!EnsureSRVCopy(native_device, linear_texture.get(), DXGI_FORMAT_R32G32_FLOAT, a) ||
                !EnsureSRVCopy(native_device, depth_texture.get(), DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS, b)) return;
            auto srvs[2] = {game_device_data.depth_upscale_linear_srv.get(), game_device_data.depth_upscale_depth_srv.get()};
            ctx->PSSetShaderResources(0, 2, srvs);""")
        path = "Shaders/The Wolf Among Us Remastered/Luma_TWAU_DepthUpscale.hlsl"
        shader = """Texture2D<float2> LinearDepth : register(t0);
            Texture2D<float> Depth : register(t1);
            void main(out float2 outLinearDepth : SV_Target0, out float outDepth : SV_Depth) {
            int2 renderSize = int2(round(OutputSize * RenderScale));
            int2 src = min(int2(pos.xy * RenderScale), renderSize - 1);
            outLinearDepth = LinearDepth.Load(int3(src, 0)); outDepth = Depth.Load(int3(src, 0)); }"""
        row = {"paths": ["main.cpp"], "fields": [{"field": "depth", "value": "rtv.linear", "detail": {}}]}
        luma._twau_depth([row], main, {path: shader})
        linear, copy = row["fields"]
        self.assertEqual(linear["detail"]["copy_channels"], "xy")
        self.assertNotIn("channels", linear["detail"])
        self.assertEqual(copy["kind"], "algorithm")
        self.assertEqual(copy["detail"]["source_origin"], [0, 0])
        self.assertIn(path, row["paths"])
        with self.assertRaises(ValueError):
            luma._twau_depth([row], main, {path: shader.replace("outDepth = Depth.Load", "outDepth = LinearDepth.Load")})


if __name__ == "__main__":
    unittest.main()
