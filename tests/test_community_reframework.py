"""The REFramework research extractor only emits source-level nonbinding facts."""
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import catalog as db
import research
import community_reframework as reader
from research_algorithms import equivalent


class Source:
    project=reader.PROJECT
    commit="a"*40
    def __init__(self):
        self.texts={
            "LICENSE":"MIT License\nCopyright (c) 2019 praydog",
            "shared/sdk/Renderer.hpp":'''struct SceneInfo { view_projection_matrix; inverse_view_projection_matrix; old_view_projection_matrix; };
            get_motion_vectors_d3d12() { return get_target_state_resource_d3d12("VelocityTarget"); }
            get_post_main_target_d3d12() { return "PostMainTarget"; }
            get_hdr_target_d3d12() { return "HDRTarget"; }
            is_fully_rendered() const { return is_enabled() && get_mirror() == nullptr && has_main_camera(); }''',
            "shared/sdk/Renderer.cpp":'''TargetState* layer::Scene::get_motion_vectors_state() { get_reflection_property<TargetState*>("VelocityTarget"); }
            ID3D12Resource* layer::Scene::get_depth_stencil_d3d12() { "DepthStencilTex"; get_d3d12_resource_container(); get_native_resource(); }
            get_scene_info() { get_reflection_property<SceneInfo*>("SceneInfo"); }
            get_jitter_disable_scene_info() { "JitterDisableSceneInfo"; }
            get_jitter_disable_post_scene_info() { "JitterDisablePostSceneInfo"; }
            RenderLayer::find_all_scene_layers() { "via.render.layer.Scene"; }
            find_fully_rendered_scene_layers() { is_fully_rendered(); get_view_id(); }
            camera_names={"MainCamera"}; name.starts_with(camera_name);''',
            "src/mods/VR.cpp":'''VR::on_pre_scene_layer_update() { if (!is_hmd_active()) {} m_disable_temporal_fix; m_scene_layer_data; }
            VR::on_scene_layer_update() { if (!is_hmd_active()) {} m_disable_temporal_fix; old_view_projection_matrix = d.view_projection_matrix; }''',
            "src/D3D11Hook.cpp":"/*if (d3d11->m_set_render_targets_hook == nullptr) { SetRenderTargets; }*/",
            **{p:"fixture source" for p in ("shared/sdk/renderer/RenderResource.hpp","include/reframework/API.hpp","src/mods/vr/D3D11Component.cpp","src/mods/VR.hpp")}}
        self.files=sorted(self.texts)
        self.hashes={}
    def text(self,path):
        value=self.texts[path]; self.hashes[path]=hashlib.sha256(value.encode()).hexdigest();return value


class ReframeworkTests(unittest.TestCase):
    def test_facts_not_bindings(self):
        source=Source(); result=research.scan(source,reader)
        self.assertEqual(research.adapter(source.project),"community_reframework")
        jobs=result["jobs"]
        self.assertEqual(len(jobs),2)
        fields=[f for j in jobs.values() for f in j["facts"]["fields"]]
        self.assertEqual(len(fields),7)
        self.assertTrue(all(f["kind"] in {"algorithm","hint"} and "method" not in f and f["detail"]["verified_sessions"]==0 for f in fields))
        self.assertEqual(jobs["reframework-reengine-scene-layer"]["facts"]["api"],"dx12")
        self.assertEqual(jobs["reframework-reengine-vr-camera-history"]["facts"]["match"]["source_context"],"VR temporal fix")
        self.assertEqual(research.scan(Source(),reader,result),result)
        # API-agnostic history facts are valid Raw, not runtime equivalents.
        vr=jobs["reframework-reengine-vr-camera-history"]["facts"]
        self.assertNotIn("api",vr)
        self.assertIsNone(equivalent(source.project,vr,vr["fields"][0]))

    def test_changed_resource_contract_requires_review(self):
        source=Source(); source.texts["shared/sdk/Renderer.hpp"]=source.texts["shared/sdk/Renderer.hpp"].replace('"VelocityTarget"','"NewTarget"')
        with self.assertRaises(db.Invalid): research.scan(source,reader)


if __name__=="__main__": unittest.main()
