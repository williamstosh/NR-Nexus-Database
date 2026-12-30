"""Small synthetic inputs for the source-only community extraction contract."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_unity as unity
from catalog import Invalid


class Source:
    def __init__(self, project=unity.UNITY, **files):
        self.project = project
        self.files = tuple(files)
        self.text = files.__getitem__


def unit(text):
    return unity.File(Source(**{"sample.cpp": text}), "sample.cpp")


class Coordinates(unittest.TestCase):
    def test_projection_offset_is_semantics_until_the_compiled_location_is_observed(self):
        shader = "PostProcessing/Resources/Shaders/TAA.cginc"
        code = {
            "LICENSE": "MIT License\nPermission is hereby granted",
            "PostProcessing/Runtime/Components/TaaComponent.cs": """
                int _Jitter = Shader.PropertyToID("_Jitter");
                const int k_SampleCount = 8;
                var jitter = GenerateRandomOffset(); jitter *= settings.jitterSpread;
                jitter.x /= context.width; jitter.y /= context.height;
                material.SetVector(Uniforms._Jitter, jitter);
                GetHaltonValue(m_SampleIndex & 1023, 2);
                GetHaltonValue(m_SampleIndex & 1023, 3);
                if (++m_SampleIndex >= k_SampleCount) {}
            """,
            shader: """
                float2 _Jitter;
                float2 uv = input.uv.xy;
                #if UNITY_UV_STARTS_AT_TOP
                uv -= _MainTex_TexelSize.y < 0 ? _Jitter * float2(1.0, -1.0) : _Jitter;
                #else
                uv -= _Jitter;
                #endif
                return tex2D(_MainTex, uv);
            """,
        }
        row, = unity.extract(Source(unity.PPS, **code))
        jitter, = row["fields"]
        self.assertEqual((jitter["kind"], jitter["field"], jitter["detail"]["units"]),
                         ("algorithm", "jitter", "uv"))
        self.assertFalse({"method", "words"} & jitter.keys())
        self.assertNotIn("shader", row["match"])
        component = "PostProcessing/Runtime/Components/TaaComponent.cs"
        code[component] += """
            #if UNITY_5_5_OR_NEWER
            context.camera.useJitteredProjectionMatrixForTransparentRendering = false;
            #endif
            public override void OnDisable()
            {
                #if UNITY_5_5_OR_NEWER
                context.camera.useJitteredProjectionMatrixForTransparentRendering = true;
                #endif
            }
        """
        original, lifecycle = unity.extract(Source(unity.PPS, **code))
        self.assertEqual(original, row)
        fact, = lifecycle["fields"]
        self.assertEqual(fact["field"], "transparent_projection_lifecycle")
        self.assertEqual(fact["kind"], "algorithm")
        self.assertTrue(fact["detail"]["source_only"])
        self.assertFalse(fact["detail"]["during_projection"])
        self.assertTrue(fact["detail"]["on_disable"])
        code[shader] = code[shader].replace("uv -=", "uv +=")
        with self.assertRaises(Invalid):
            unity.extract(Source(unity.PPS, **code))

    def test_native_declarations_do_not_leak_across_embedded_passes(self):
        shader = unit("""
            cbuffer Frame : register(b1) {}
            Out : register(u5)
            In : register(t3)
            [numthreads(4, 5, 1)]
            cbuffer Frame : register(b0) {}
            New : register(t4)
            Out : register(u8)
            [numthreads(8, 9, 1)]
        """)
        submit = unit("ctx.Dispatch(params)")
        first = unity._cs_bindings(shader, submit, ["In"], ["Out"], "Frame")
        second = unity._cs_bindings(shader, submit, ["New"], ["Out"], "Frame", 1)
        self.assertEqual(first["workgroup"], [4, 5, 1])
        self.assertEqual(first["bindings"]["u"]["Out"], 5)
        self.assertEqual(second["workgroup"], [8, 9, 1])
        self.assertEqual(second["bindings"], {"t": {"New": 4}, "u": {"Out": 8}, "b": {"Frame": 0}})
        for name, index in (("New", 0), ("In", 1), ("In", 2)):
            with self.assertRaises(Invalid):
                unity._cs_bindings(shader, submit, [name], ["Out"], "Frame", index)

    def test_overlap_and_unreferenced_shader(self):
        code = unit("A:register(t2) B:register(t2) X:register(u0) [numthreads(8,8,1)]")
        with self.assertRaises(Invalid):
            unity._cs_bindings(code, unit("Dispatch(5)"), ["A", "B"], ["X"], None)
        with self.assertRaises(Invalid):
            unity._cs_bindings(code, unit("// Dispatch(1)"), ["A"], ["X"], None)

    def test_parent_type_and_property_are_distinct(self):
        source = unit('/* camera.value = FieldOffset(T, "wrong");\n*/\n'
                      'camera.value = FieldOffset(Child(cls.id, "container"), "actual", true);\n'
                      'alt.value = OptionalOffset(state.kind, "other", false);')
        member = source.property("camera.value")
        self.assertEqual(member[1], "actual")
        self.assertEqual(source.property("alt.value")[1], "other")
        field = source.field("camera", "binding", member, member[1])
        self.assertEqual(field["line"], 3)
        self.assertNotIn("words", field)
        with self.assertRaises(Invalid):
            source.property("absent.value")

    def test_property_bindings_and_order(self):
        f = unit('old = Shader.PropertyToID("One"); // fake = Shader.PropertyToID("Wrong");\n'
                 'new = Shader.PropertyToID("Two");')
        props = unity._managed_properties(f)
        self.assertEqual({name: hit[2] for name, hit in props.items()}, {"old": "One", "new": "Two"})
        f.sequence("One", "Two")
        with self.assertRaises(Invalid):
            f.sequence("Two", "One")

    def test_std140_layout_includes_vec3_tail_padding_and_alignment(self):
        f = unit("layout(std140) uniform Example { int a; mat4 b; vec3 c; float d; vec2 e; int f; vec4 g[3]; };")
        self.assertEqual(unity._std140(f, "Example"),
                         {"a": 0, "b": 16, "c": 80, "d": 92, "e": 96, "f": 104})
        with self.assertRaises(Invalid):
            unity._std140(unit("layout(std140) uniform Example { mat3 bad; };"), "Example")

    def test_records_do_not_share_mutable_bindings(self):
        source = unit("anchor")
        field = source.field("motion", "algorithm", "anchor", "candidate", offsets=[2])
        record = unity._entry("test", "Demo", "Unity", "dx11", unity.GPL, [], "Synthetic.",
                              {"pass": "test"}, [field])
        record["fields"][0]["detail"]["offsets"].append(3)
        self.assertEqual(field["detail"]["offsets"], [2])


class GameEvidence(unittest.TestCase):
    @staticmethod
    def records():
        catalog = """| Game | Upscales | In game, choose | Tested with | Notes |
|---|---|---|---|---|
| Sample | Yes | TAA or STP | DX11, Vulkan | hidden link |
| Unknown | Not reported | Automatic | Not reported | |
| Game | Why |
|---|---|
| Closed | Custom renderer |
| Legacy | OpenGL Core only, unavailable on D3D11 and Vulkan |
"""
        tech = """| Game | Unity | Pipeline | Runtime | What the bridge takes over | Tested on | Built with |
|---|---|---|---|---|---|---|
| Sample | 1234.5 | URP 99 | Mono | STP, TAA | STP: D3D11, Vulkan; TAA: Vulkan | D3D12 |
| Unknown | ? | Custom | ? | TAA | ? | D3D11 |
| Beat Saber (2.0.0) | 1.3 | VR | Mono | TAA | D3D11 | D3D11 |
| Game | Unity | Pipeline | Why |
|---|---|---|---|
| Beat Saber 1.0.0 (2.0.0 works) | 1.2 | Built-in | No TAA |
"""
        data = Source(**{"COMPATIBILITY.md": catalog, "docs/GAMES_TECHNICAL.md": tech})
        return {row["id"]: row for row in unity._unity_hints(data)}

    def test_source_reports_stay_hints_and_filter_by_pass(self):
        rows = self.records()
        dx11, vk = rows["reported-sample-dx11"], rows["reported-sample-vulkan"]
        self.assertEqual(dx11["fields"][0]["detail"]["choices"], ["stp"])
        self.assertEqual(vk["fields"][1]["detail"]["modes"], ["stp", "taa"])
        self.assertEqual(dx11["engine_version"], "1234.5")
        self.assertEqual(dx11["paths"], ["COMPATIBILITY.md", "docs/GAMES_TECHNICAL.md"])
        self.assertNotIn("hidden link", str(rows))
        self.assertTrue(all(f["kind"] == "hint" and f["score"] < 95
                            for x in rows.values() for f in x["fields"]))

    def test_available_apis_do_not_imply_observed_apis(self):
        rows = self.records()
        self.assertNotIn("reported-sample-dx12", rows)
        self.assertIsNone(rows["reported-unknown-unknown"]["api"])
        self.assertNotIn("engine_version", rows["reported-unknown-unknown"])
        self.assertEqual(rows["reported-unknown-unknown"]["match"]["build_apis"], ["dx11"])
        self.assertEqual([r["api"] for r in rows.values() if r["game_id"] == "legacy"], ["opengl"])

    def test_negative_source_is_per_game_version(self):
        rows = self.records()
        current = rows["reported-beat-saber-dx11"]
        old = rows["obstacle-beat-saber-unknown"]
        self.assertEqual(current["game_id"], old["game_id"])
        self.assertEqual(current["match"]["game_version"], "2.0.0")
        self.assertEqual(old["match"]["game_version"], "1.0.0")
        self.assertEqual(rows["obstacle-closed-unknown"]["fields"][0]["detail"]["categories"],
                         ["custom-renderer"])

    def test_unsupported_project_or_changed_license(self):
        with self.assertRaises(Invalid):
            unity.extract(Source("unrelated/provider"))
        for project in (unity.UNITY, unity.SIRIS, unity.WOTR):
            with self.assertRaises(Invalid):
                unity.extract(Source(project, LICENSE="Changed"))


if __name__ == "__main__":
    unittest.main()
