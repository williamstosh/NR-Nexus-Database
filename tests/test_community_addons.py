"""Exercise shader selection and binding changes with synthetic inputs only."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import community_addons as addons


class Source:
    def __init__(self, **files):
        self.files = tuple(files)
        self.text = files.__getitem__


def unit(code):
    return addons.Unit(Source(**{"test.cpp": code}), "test.cpp")


def example(folder, doc, files, documentation=""):
    return Source(**{
        "LICENSE": "MIT License\nExample by Gabarsolon",
        "README.md": f"| Sample | [{folder}]({folder}) |",
        f"{folder}/README.md": "Example.exe",
        f"docs/{doc}.md": documentation,
        **{f"{folder}/src/{name}": text for name, text in files.items()},
    })


def binding(record, role):
    return next(f for f in record["fields"] if f["field"] == role and "method" in f)


# Small search fixtures, not source modules. Non-default slots and offsets
# distinguish reads of bound ranges from absolute indices in private arrays.
HASHER = """hash = 2166136261u;
for(i=0;i<desc->code_size;i++) hash = (hash ^ bytes[i]) * 16777619u;
"""

RACER = HASHER + """
ID3D11DeviceContext; pipeline_subobject_type::compute_shader;
kTaaShaderHash = 0x00000013; kTaaDofShaderHash = 0x000000A7;
CSGetShader(&shader, args);
if(!pixel && (hash == kTaaShaderHash || hash == kTaaDofShaderHash)) record();
Feature_Flags_DepthInverted; pInMotionVectors = velocity;
InMVScaleX = -0.5f * g_width; InMVScaleY = 0.5f * g_height;
CSGetShaderResources(3, 5, srvs); CSGetUnorderedAccessViews(2, 4, uavs);
// srvs[0]->GetResource(&depth);
trace("srvs[0]->GetResource(&velocity)");
srvs[1]->GetResource(&depth); srvs[4]->GetResource(&velocity);
srvs[2]->GetResource(&color); uavs[1]->GetResource(&output);
CSGetConstantBuffers1(7, 1, &buffer, &first, &count);
data = mapped + first * 16;
jitter_from_matrices(constants + 96, constants + 80, data);
a=inv_jittered[r*4+c]; b=inv_unjittered[r*4+c];
x=g_current.x * g_width * 0.5f; y=-g_current.y * g_height * 0.5f;
kUpscaleXShaderHash = 0x1e; kUpscaleYShaderHash = 0x2a;
PSGetShader(&shader, args);
if (hash==kUpscaleXShaderHash) {
    PSGetShaderResources(1,1,&input);
    source=resource_of(input); g_final_source=current_clone(source) ? source : 0;
}
if (hash==kUpscaleYShaderHash) {
    OMGetRenderTargets(1,&target,nullptr);
    composite=current_clone(g_final_source); CopyResource(destination,composite->texture);
}
"""


class Addons(unittest.TestCase):
    def test_view_ray_resolve_keeps_the_ray_buffer_and_noncontiguous_w(self):
        source = """PSGetConstantBuffers(0, 2, constants);
        cbuffer Viewport : register(b0) { float4 V[40]; };
        cbuffer Antialias : register(b1) { float4 Params0; float4 Params1; };
        distance = Params1.y / (depth - Params1.x);
        view = float4((uv * Params0.xy + Params0.zw) * distance, -distance, 1.0);
        world = float4(dot(view,V[8]),dot(view,V[9]),dot(view,V[10]),1.0);
        clip = float3(dot(world,V[15]),dot(world,V[16]),dot(world,V[18]));"""

        def read(text):
            code = unit(text)
            return addons.view_ray_camera(code, code.slots("constants", "PS", "ConstantBuffers"))[0]

        self.assertEqual(read(source)["words"], [0, 128, 240, 1, 0])
        for changed in (source.replace("V[18]", "V[17]"), source.replace("b1", "b3")):
            with self.assertRaises(ValueError):
                read(changed)

    def test_dispatch_and_composite_use_distinct_bindings(self):
        rows = addons.extract(example("nfs2015", "nfs-2015", {"dlss.cpp": RACER}))
        self.assertEqual([r["match"]["shader"]["hash"] for r in rows],
                         ["00000013", "000000a7", "0000001e", "0000002a"])
        for row in rows[:2]:
            self.assertEqual(row["match"]["stage"], "cs")
            self.assertEqual(binding(row, "color")["words"], [5])
            self.assertEqual(binding(row, "motion")["words"], [7])
            self.assertEqual(binding(row, "motion")["value"], "srv.xy.ndc-+")
            self.assertEqual(binding(row, "depth")["words"], [4])
            self.assertEqual(binding(row, "pass")["words"], [3])
            self.assertEqual(binding(row, "camera")["words"], [7, 320])
            self.assertEqual(binding(row, "jitter")["words"], [7, 384, 320])
            depth_line = binding(row, "depth")["line"]
            self.assertIn("srvs[1]", RACER.splitlines()[depth_line - 1])
        self.assertEqual(binding(rows[2], "color")["words"], [1])
        self.assertEqual([f["field"] for f in rows[3]["fields"]], ["pass"])

    def test_changed_hash_or_out_of_range_binding_requests_review(self):
        for changed in (RACER.replace("16777619u", "42u"), RACER.replace("3, 5, srvs", "3, 4, srvs")):
            with self.subTest(changed=changed[:80]), self.assertRaises(ValueError):
                addons.extract(example("nfs2015", "nfs-2015", {"dlss.cpp": changed}))

    def test_role_order_and_swizzle_follow_each_decoder(self):
        views = unit("""PSGetShaderResources(8,5,views);
            g_dlss.pack(ctx, views[3], views[2], views[0]);""")
        header = """inputs[]{source, velocity, device_depth};
        Feature_Flags_DepthInverted; factor=float2(0.5,-0.5);
        DepthOut[p.xy]=Depth.Load(loc);"""
        for swizzle, expected in [("gb", "yz"), ("rg", "xy")]:
            decoder = unit(header + f"v=Velocity.Load(loc).{swizzle} - ProjectionJitter;")
            _, slots = addons.packed_views(views, decoder, None)
            self.assertEqual(slots, (11, 10, 8))
            self.assertEqual(addons.resident_channels(decoder), expected)
        with self.assertRaises(ValueError):
            addons.resident_channels(unit(header + "v=Velocity.Load(loc).xy;"))

    def test_unconfirmed_port_does_not_gain_a_reader_from_matching_slots(self):
        code = HASHER + """
        device_api::d3d11;
        kUpscaleShader = 0x11111111; kUpscaleShaderFinal = 0x22222222;
        chosen = upscale_hash == kUpscaleShader || upscale_hash == kUpscaleShaderFinal;
        PSGetShaderResources(upscale_hash == kUpscaleShaderFinal ? 5 : 3,1,&source);
        OMGetRenderTargets(1,&target,nullptr); source->GetResource(&input);
        g_dlss.evaluate(ctx,input,g_jitter,params);
        """
        for folder, note in (("re2", "not checked in RE2: 22222222"),
                             ("re3", "22222222 in t5 after tone mapping and HUD")):
            src = example(folder, folder, {"sample.cpp": code}, note)
            game = addons.Game(src, folder, "Example", folder, folder)
            source = game.unit("sample.cpp")
            game.api("dx11", source)
            addons.resident_upscale(game, source, source)
            scene, final = game.records
            self.assertEqual(binding(scene, "color")["words"], [3])
            if folder == "re2":
                self.assertEqual(final["fields"][0]["kind"], "hint")
                self.assertNotIn("method", final["fields"][0])
            else:
                self.assertEqual(binding(final, "color")["words"], [5])
                self.assertTrue(binding(final, "color")["detail"]["includes_hud"])

    def test_gl_sampler_names_and_camera_upload_are_separate(self):
        grade = 'color=bound_texture(t_pipe,"samp_scene"), depth=bound_texture(t_pipe,"samp_z")'
        core = """
        glGetUniformLocation(program,name); glGetUniformiv(program,location,&unit);
        glActiveTexture(interop::GL_TEXTURE0_+unit); glGetIntegerv(GL_TEXTURE_BINDING_2D,&texture);
        c.ssr=it->second.hash[5]==0xabcd; c.grade=it->second.hash[5]==0xfedc;
        if(first==0 && count>=48 && classify(t_pipe).ssr) {
            memcpy(g_vp_cur,static_cast<const float *>(values)+24,n);
            memcpy(g_inv_cur,static_cast<const float *>(values)+2,n);
        }
        memcpy(g_vp_prev,g_vp_cur,n);
        if(!classify(t_pipe).grade) return;
        SAMPLERS;
        if(c.grade&&active) { SAMPLERS; }
        g_engine.run(color,depth,0,reprojection());
        v.x+=g_jx; v.y+=g_jy;
        """.replace("SAMPLERS", grade)
        decoder = "d=texelFetch(uDepth,p,0).r; oDepth=d; oMotion=motion; v=(other-uv)*uSize;"
        files = {"loader.cpp": HASHER + "device_api::opengl", "core.cpp": core, "dlss.h": decoder}
        doc = "48 words at location 5: forward z, RGBA8"
        camera, color = addons.extract(example("wolfneworder", "wolfenstein-tno", files, doc))
        self.assertEqual(camera["api"], "opengl")
        self.assertEqual(binding(camera, "camera")["words"], [5, 96])
        self.assertEqual(binding(color, "color")["value"], "samp_scene")
        self.assertEqual(binding(color, "depth")["value"], "samp_z")
        self.assertNotIn("words", binding(color, "depth"))
        self.assertTrue(all(f["kind"] == "algorithm" for f in color["fields"] if f["field"] == "motion"))
        files["core.cpp"] = core.replace("samp_z", "samp_alt", 1)
        with self.assertRaisesRegex(ValueError, "samplers separately"):
            addons.extract(example("wolfneworder", "wolfenstein-tno", files, doc))


if __name__ == "__main__":
    unittest.main()
