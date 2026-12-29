"""Synthetic shader fragments for nonzero descriptor spaces."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_danish as danish
import project_research as project
import research


class Source:
    project = "GreatDanish1026/renodx"

    def __init__(self, code):
        self.files = {"src/games/demo/render_0x12345678.cs_6_6.hlsl": code,
                      "src/utils/shader.hpp": "ComputeCRC32(static_cast<const uint8_t*>(desc->code), desc->code_size);",
                      "LICENSE": "MIT License\nPermission is hereby granted"}

    def text(self, path):
        return self.files[path]


def extract(code):
    row, = danish.extract(Source(code))
    return row


HEADER = """cbuffer SceneConstantBuffer : register(b9, space18) {
    uint4 counter;
    float4 _bufferSizeAndInvSize;
    float4 points[2];
    column_major float4x4 _invViewProjRelative;
    column_major float4x4 _projToPrevProj;
    float4 _nearFarProj;
}"""


class TextureSpaces(unittest.TestCase):
    def test_projected_depth_retains_space_and_learning_grade(self):
        row = extract(HEADER + """
            Texture2D<float4> g_depth : register(t39, space36);
            float4 _1 = g_depth.Load(int3(SV_DispatchThreadID.xy, 0));
            float _2 = max(1.0000000116860974e-07f, _1.x);
            float _3 = _nearFarProj.x / _2;
            float _4 = mad((_invViewProjRelative[3].z), _2, bias);""")
        field, = row["fields"]
        self.assertEqual((field["score"], field["method"], field["words"]), (91, "shader.srv.space", [39, 36]))
        info = field["detail"]
        self.assertEqual((info["srv"], info["register_space"], info["channels"]), (39, 36, "x"))
        self.assertEqual(info["near_x"], {"cbv": 9, "register_space": 18, "offset_bytes": 192})
        self.assertEqual(info["inverse_projection"]["offset_bytes"], 64)
        self.assertTrue(info["reversed_z"])
        raw = {"repository": Source.project, "extractor": "community_danish",
               "jobs": {"pass": {"facts": research.normalize(row), "source_commit": "0" * 40, "version": 1}}}
        rules, items = project.compile_rules([raw], {}, set(), "2026-12-29")
        rule, = rules.values()
        self.assertEqual(rule["fields"][0]["confidence"]["score"], 90)
        self.assertEqual(items[0][-1]["state"], "learning")

    def test_same_register_keeps_legacy_space_zero_separate(self):
        row = extract(HEADER + """
            Texture2D<float> DepthMap : register(t3);
            Texture2D<float> g_depth : register(t3, space9);
            float _1 = DepthMap.Load(pos);
            float _2 = g_depth.Load(pos);
            float _3 = max(1.0000000116860974e-07f, _2.x);
            float _4 = mad((_invViewProjRelative[3].z), _3, offset);""")
        legacy, explicit = row["fields"]
        self.assertEqual((legacy["method"], legacy["words"]), ("shader.srv", [3]))
        self.assertEqual((explicit["method"], explicit["words"]), ("shader.srv.space", [3, 9]))
        self.assertNotIn("reversed_z", explicit["detail"])

    def test_background_test_and_unrelated_division_do_not_promote_depth(self):
        field, = extract(HEADER + """
            Texture2D<float> g_depth : register(t30, space36);
            float _2 = g_depth.Sample(s, float2(TEXCOORD.x, TEXCOORD.y));
            bool valid = _2.x < 1.0000000116860974e-07f;
            float _3 = max(1.0000000116860974e-07f, _22.x);
            float _4 = _nearFarProj.x / _3;
            // float ignored = _nearFarProj.x / max(1.0000000116860974e-07f, _2.x);
            """)["fields"]
        self.assertEqual(field["detail"]["usage"], "background-test")
        self.assertNotIn("method", field)

    def test_packed_opaque_depth_is_not_a_scalar_depth_view(self):
        field, = extract("""
            Texture2D<uint> g_depthOpaque : register(t7, space12);
            uint _5 = g_depthOpaque.Load(int3(x, y, 0));
            int _6 = (_5.x) >> 24;
            float _7 = float((_5.x & 16777215)) * 5.960465188081798e-08f;""")["fields"]
        self.assertEqual(field["detail"]["encoding"], "packed-unorm24")
        self.assertIn("upper_byte_line", field["detail"])
        self.assertNotIn("method", field)

    def test_stencil_substitution_keeps_only_the_device_depth_hint(self):
        depth, opaque = extract(HEADER + """
            Texture2D<float> g_depth : register(t24, space36);
            Texture2D<uint> g_depthOpaque : register(t28, space36);
            Texture2D<uint2> g_stencil : register(t29, space36);
            int _1 = int(SV_Position.x);
            int _2 = int(SV_Position.y);
            float _3 = g_depth.Load(int3(_1, _2, 0));
            uint2 _4 = g_stencil.Load(pos);
            int _5 = _4.x & 127;
            bool _6 = (_5 == 24);
            [branch] if (_6) {
                uint _7 = g_depthOpaque.Load(pos);
                _8 = float((_7.x & 16777215)) * 5.960465188081798e-08f;
            } else { _8 = _3.x; }
            float _9 = max(1.0000000116860974e-07f, _8);
            float _10 = _nearFarProj.x / _9;""")["fields"]
        info = depth["detail"]
        self.assertEqual(info["first_coordinates"], "sv-position-texel")
        self.assertTrue(info["conditional"])
        self.assertEqual(info["alternate"]["stencil_srv"], 29)
        self.assertEqual(info["alternate"]["srv"], opaque["detail"]["srv"])
        self.assertEqual(depth["words"], [24, 36])
        self.assertNotIn("method", opaque)

    def test_sparse_velocity_keeps_the_camera_branch(self):
        field, = extract(HEADER + """
            Texture2D<float2> g_velocity : register(t92, space36);
            Texture2D<uint2> g_stencil : register(t50, space36);
            uint2 _1 = g_stencil.Load(pos);
            if (_1.x & 128) {
                float2 _5 = g_velocity.Load(pos);
                _6 = (_5.x * 2.0f);
                _7 = (_5.y * 2.0f);
            } else {
                _6 = ((_projToPrevProj[0].z / _8) - _9);
                _7 = ((_projToPrevProj[1].z / _8) - _10);
            }
            float _11 = (_6 * 0.5f) + _12;
            float _13 = _14 - (_7 * 0.5f);""")["fields"]
        info = field["detail"]
        self.assertEqual(info["selector"]["srv"], 50)
        self.assertEqual(info["clip_to_previous"]["offset_bytes"], 128)
        self.assertEqual(info["uv_displacement"], ["x", "-y"])
        self.assertNotIn("replacement_jitter", info)
        self.assertNotIn("method", field)

    def test_blur_and_color_outputs_do_not_become_temporal_inputs(self):
        color, motion = extract("""
            Texture2D<float4> g_sceneColor : register(t31, space36);
            Texture2D<float2> g_velocity : register(t33, space36);
            RWTexture2D<float4> g_albedo : register(u9, space38);
            float4 _2 = g_sceneColor.Load(int3(SV_DispatchThreadID.xy, 0));
            float2 _3 = g_velocity.Load(pos);
            float _4 = _3.x * _motionBlurParam.x;
            g_albedo[pos] = _2;""")["fields"]
        write, = color["detail"]["texture_writes"]
        self.assertEqual((write["uav"], write["register_space"]), (9, 38))
        self.assertEqual(motion["detail"]["usage"], "motion-blur")
        self.assertNotIn("pixel_scale", motion["detail"])
        self.assertFalse(any("method" in f for f in (color, motion)))


if __name__ == "__main__":
    unittest.main()
