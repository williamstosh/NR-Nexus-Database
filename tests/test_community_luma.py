"""Offline synthetic Luma observations. No publisher checkout, Git or network required."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import community_luma as luma


class Snapshot:
    def __init__(self, name, main, extra=None, crc=True):
        self.files = {
            "LICENSE.md": (ROOT/"sources/luma-license.md").read_text("utf-8"),
            "Source/Games/"+name+"/main.cpp": main,
        }
        if crc:
            self.files.update({
                luma.HASH: "int BinToHash(bytes bin, int size) { return compute_crc32(data(bin), size); }",
                luma.CORE: ("bool strip_original_shaders_debug_data = false;\n"
                            "auto crc = Shader::BinToHash(data(orig_desc->code), orig_desc->code_size);"),
            })
        self.files.update(extra or {})
        self.read = set()

    def text(self, key):
        self.read.add(key)
        return self.files[key]


def matching(snapshot, h):
    return next(r for r in luma.extract(snapshot) if r["match"].get("shader", {}).get("hash") == h)


def locations(r):
    return {(f["field"], f["value"], tuple(f["words"])) for f in r["fields"] if "words" in f}


class CommunityLuma(unittest.TestCase):
    def test_array_base_and_output_are_independent(self):
        data = """
        ShaderHashesList check = { .compute_shaders = {0xAB0012FEu} };
        if (original_shader_hashes.Contains(check)) {
            ctx->CSGetShaderResources(2, 3, &reads[0]);
            reads[2]->GetResource(&motion);
            reads[0]->GetResource(&scene);
            reads[1]->GetResource(&depth);
            ctx->CSGetUnorderedAccessViews(3, 1, &u);
            u->GetResource(&resolved);
        }
        """
        src = Snapshot("Test", data)
        r = matching(src, "ab0012fe")
        self.assertEqual(r["match"]["stage"], "cs")
        self.assertEqual(r["match"]["shader"]["algorithm"], "crc32")
        self.assertEqual(locations(r), {("depth", "srv", (3,)), ("motion", "srv", (4,)),
                                        ("color", "srv", (2,)), ("pass", "uav", (3,))})
        self.assertEqual([f["line"] for f in r["fields"]], [4, 4, 4, 8])
        self.assertTrue(all(f["score"] >= 95 and f["format"] == 0 for f in r["fields"]))
        self.assertTrue(set(r["paths"]) <= src.read)
        self.assertEqual(luma.extract(src), luma.extract(src))

    def test_debug_hash_and_absent_crc_proof(self):
        main = """
        ids.pixel_shaders.emplace(0x11335577);
        if (original_shader_hashes.Contains(ids)) {
            ctx->PSGetShaderResources(7, 1, srv.put());
            srv->GetResource(depth.put());
        }"""
        for prefix, crc, expected in (("strip_original_shaders_debug_data = true;", True, "crc32-stripped"),
                                      ("#if 0\nstrip_original_shaders_debug_data = true;\n#endif", True, "crc32"),
                                      ("", False, "luma-unverified")):
            src = Snapshot("Example", prefix+"\n"+main, crc=crc)
            record = matching(src, "11335577")
            self.assertEqual(record["match"]["shader"]["algorithm"], expected)
            self.assertEqual(record["fields"][0]["score"] >= 95, expected == "crc32")

    def test_distinct_scopes_and_inactive_observations(self):
        src = Snapshot("Different Bindings", """
        ids.pixel_shaders.emplace(Shader::Hash_StrToNum("01020304"));
        more.pixel_shaders.emplace(0x00000002);
        if (original_shader_hashes.Contains(ids)) {
            ctx->PSGetShaderResources(0, 1, &a);
            a->GetResource(&depth);
        }
        if (original_shader_hashes.Contains(more)) {
            // ctx->PSGetShaderResources(9, 1, &foo);
            ctx->PSGetShaderResources(0, 1, &b);
            b->GetResource(&scene);
            ctx->OMGetRenderTargets(2, &targets[0], nullptr);
            targets[1]->GetResource(&output);
        }
        #if 0
        if (original_shader_hashes.Contains(ids)) {
            ctx->PSGetShaderResources(7, 1, &srv);
            srv->GetResource(&velocity);
        }
        #endif
        if (other) {
            ctx->PSGetShaderResources(8, 1, &surface);
            surface->GetResource(&history);
        }
        if (original_shader_hashes.Contains(ids) && false) {
            ctx->PSGetShaderResources(5, 1, &t);
            t->GetResource(&history);
        }
        """)
        self.assertEqual(locations(matching(src, "01020304")), {("depth", "srv", (0,))})
        self.assertEqual(locations(matching(src, "00000002")), {("color", "srv", (0,)), ("pass", "rtv", (1,))})

    def test_ambiguous_or_modified_resources_are_not_direct(self):
        main = """
        ids.compute_shaders.emplace(0x0AAFFEE0);
        if (original_shader_hashes.Contains(ids)) {
            ctx->CSGetShaderResources(0, 2, reads.data());
            reads[0]->GetResource(&scene);
            reads[1]->GetResource(&scene_alt);
            reads[2]->GetResource(&depth);
            ctx->CSSetShaderResources(0, 1, &custom);
            reads[0]->GetResource(&motion);
        }
        """
        r = matching(Snapshot("Test", main), "0aaffee0")
        self.assertEqual(locations(r), {("color", "srv", (0,)), ("color", "srv", (1,))})
        self.assertTrue(all(f["score"] < 95 for f in r["fields"]))

    def test_replacement_shader_and_exceptions(self):
        effect = "Texture2D SceneDepth : register(t3);\nfloat d = SceneDepth.Load(pos);"
        files = {
            "Shaders/Example/Depth_0x98765000.ps_5_0.hlsl": effect,
            "Shaders/Example/Depth_0x98765001.ps_5_0.hlsl": "// Unreal Engine EULA\n"+effect,
            "Shaders/Example/Depth_0x98765002.ps_5_0.hlsl": "// SPDX-License-Identifier: MIT\n"+effect,
            "Shaders/Example/Depth_0x98765003.ps_5_0.hlsl": effect.splitlines()[0],
            "Shaders/Example/Luma_Motion_0x98765004.ps_5_0.hlsl": effect,
            "Source/External/third_party.cpp": "external input",
        }
        src = Snapshot("Example", "", files)
        rows = luma.extract(src)
        self.assertEqual(len(rows), 1)
        field = rows[0]["fields"][0]
        self.assertEqual((field["kind"], field["field"], field["detail"]["srv"]), ("hint", "depth", 3))
        self.assertNotIn("method", field)
        self.assertEqual(rows[0]["license"], luma.LICENSE)
        self.assertNotIn("Source/External/third_party.cpp", src.read)
        src.files["LICENSE.md"] += "Additional terms"
        with self.assertRaisesRegex(ValueError, "redistribution"):
            luma.extract(src)

    def test_no_velocity_variant_and_dummy_never_transfer(self):
        src = Snapshot("Middle-earth Shadow of War", """
        int shader_hash_TAA = 0x87654321;
        int shader_hash_TAA_no_velocity = 0x12345678;
        if (original_shader_hashes.Contains(shader_hashes_TAA)) {
            bool is_has_vel = original_shader_hashes.pixel_shaders[0] == shader_hash_TAA;
            ctx->PSGetShaderResources(0, srvs.size(), srvs.data());
            if (is_has_vel) {
                srvs[0]->GetResource(resource_mvs.put());
                srvs[1]->GetResource(resource_scene.put());
            } else {
                srvs[0]->GetResource(resource_scene.put());
            }
            draw.motion_vectors = use_real ? actual.get() : sr_dummy_black_mvs_resource.get();
        }
        """)
        normal = matching(src, "87654321")
        missing = matching(src, "12345678")
        self.assertEqual(locations(normal), {("motion", "srv", (0,)), ("color", "srv", (1,))})
        self.assertEqual(locations(missing), {("color", "srv", (0,))})
        self.assertEqual([f["kind"] for f in missing["fields"] if f["field"] == "motion"], ["blocked"])

    def test_engine_identities_and_path_qualified_executables(self):
        src = Snapshot("Unity Engine", """
        {{ "One.exe", "Other.exe" }, MAKE_GAME_INFO("Title One", "")},
        """, {"Source/Games/Unreal Engine/main.cpp": "",
              "Source/Games/Unreal Engine/includes/game_id.h":
                  r'{{ L"PrivateFolder\\Launcher.exe" }, GameInfo{"Title Two", UE_GAME_ID(B)}}'})
        rows = {r["game_id"]: r for r in luma.extract(src)}
        self.assertEqual(rows["title-one"]["executables"], ["One.exe", "Other.exe"])
        self.assertNotIn("executables", rows["title-two"])
        self.assertEqual(rows["title-two"]["engine"], "Unreal Engine")
        self.assertFalse(rows["title-one"]["fields"])

    def test_pass_family_shares_only_explicit_signatures(self):
        data = """
        const auto title = "Example including Death of the Outsider";
        family.compute_shaders.emplace(0x00000011); // DH2
        family.compute_shaders.emplace(0x00000022); // DH DOTO
        family.compute_shaders.emplace(0x00000033); // DH2 + DH DOTO
        if (original_shader_hashes.Contains(family)) {
            gpu->CSGetShaderResources(4, 1, &tex);
            tex->GetResource(&velocity);
        }
        """
        rows = {r["game_id"]: r for r in luma.extract(Snapshot("Dishonored 2", data))}
        self.assertEqual(len(rows), 2)
        for game, own in (("dishonored-2", "00000011"), ("dishonored-death-of-the-outsider", "00000022")):
            self.assertEqual([h["hash"] for h in rows[game]["match"]["shaders"]], [own, "00000033"])

    def test_sibling_scopes_cannot_reuse_a_local_getter(self):
        src = Snapshot("Example", """
        ids.pixel_shaders.emplace(0x00000008);
        if (original_shader_hashes.Contains(ids)) {
            { ctx->PSGetShaderResources(0, 1, &surface); }
            { surface->GetResource(&motion); }
        }
        """)
        self.assertFalse(any(f.get("method") for r in luma.extract(src) for f in r["fields"]))

    def test_smaa_depth_estimate_cannot_substitute_for_the_sr_decoder(self):
        name = "Borderlands 2 and The Pre-Sequel"
        src = Snapshot(name, """
        int kTonemapHash = 0x11111111;
        int kTonemapHash_v281 = 0x22222222;
        void render() {
            if (hashes.Contains(kTonemapHash, pixel) || hashes.Contains(kTonemapHash_v281, pixel)) {
                ctx->PSGetShaderResources(0, 1, scene_srv.put());
                gd.srv_scene_depth = scene_srv;
                capture(gd.srv_scene_depth.get());
            }
            use("Luma_BL2TPS_DepthExtract");
            return IsBL2Tonemap(hashes) || IsTPSTonemap(hashes);
        }
        """, {"Shaders/"+name+"/Luma_BL2TPS_DepthExtract.hlsl":
              "Texture2D scene : register(t0);\nfloat sample = scene.Load(p).a;"})
        self.assertFalse(any(f["field"] == "depth" for r in luma.extract(src) for f in r["fields"]))

    def test_ue_post_process_override_is_not_a_game_engine_version(self):
        header = """
        int post_process_engine_version_override;
        auto map = {{{L"Known.exe"}, GameInfo{"Test Title", UE_GAME_ID(TEST), 412}}};
        """
        src = Snapshot("Unreal Engine", "", {"Source/Games/Unreal Engine/includes/game_id.h": header})
        row = next(r for r in luma.extract(src) if r["game_id"] == "test-title")
        self.assertEqual(row["match"]["post_process_version_override"], "4.12")
        self.assertNotIn("engine_version", row)

    def test_stencil_and_rendering_policy_are_distinct_from_sensor_input(self):
        src = Snapshot("Example", """
        ids.compute_shaders.emplace(0xFA000000);
        if (original_shader_hashes.Contains(ids)) {
            ctx->CSGetShaderResources(0, 1, &srv_stencil);
            srv_stencil->GetResource(&depth_resource);
        }
        texture_upgrade_formats = {
            reshade::api::format::r16_float,
        #if 0
            reshade::api::format::r32_float,
        #endif
        };
        """)
        r = matching(src, "fa000000")
        self.assertEqual(r["fields"][0]["kind"], "algorithm")
        self.assertNotIn("words", r["fields"][0])
        policy = next(r for r in luma.extract(src) if r["id"].endswith("module"))
        self.assertEqual(policy["fields"][0]["detail"]["formats"], ["r16_float"])


if __name__ == "__main__":
    unittest.main()
