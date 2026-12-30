"""Extract REFramework engine-resource facts, not executable Nexus bindings."""
from catalog import require
from community_prism3d import Evidence

VERSION = 1
PROJECT = "praydog/REFramework"


def field(source, name, kind, anchor, value, score, **detail):
    return source.field(name, kind, anchor, value, score=score,
                        nexus_consumption="unverified", verified_sessions=0, **detail)


def row(key, name, reason, context, paths, fields, **scope):
    return dict(id=key,name=name,reason=reason,license="MIT",engine="RE Engine",
                game_id=None,match=dict(scope="engine",engine="RE Engine",source_context=context,**scope),
                paths=paths,fields=fields,**scope)


def extract(src):
    require(src.project == PROJECT, "unexpected REFramework upstream")
    license = Evidence(src,"LICENSE")
    license.find(r"MIT License")
    license.find(r"Copyright \(c\) 2019 praydog")
    h = Evidence(src,"shared/sdk/Renderer.hpp")
    c = Evidence(src,"shared/sdk/Renderer.cpp")
    vr = Evidence(src,"src/mods/VR.cpp")
    # Validate the actual named resource and native getter, not a presumed SDK ABI.
    motion = c.find(r"TargetState\* layer::Scene::get_motion_vectors_state\(\).*?get_reflection_property<[^>]+>\(\"VelocityTarget\"\)")
    h.find(r"get_motion_vectors_d3d12\(\).*?get_target_state_resource_d3d12\(\"VelocityTarget\"\)")
    depth = c.find(r"ID3D12Resource\* layer::Scene::get_depth_stencil_d3d12\(\).*?\"DepthStencilTex\".*?get_d3d12_resource_container\(\).*?get_native_resource\(\)")
    camera = h.find(r"struct SceneInfo\s*\{.*?view_projection_matrix;.*?inverse_view_projection_matrix;.*?old_view_projection_matrix;")
    c.find(r"get_scene_info\(\).*?get_reflection_property<SceneInfo\*>\(\"SceneInfo\"\)")
    jitter = c.find(r"get_jitter_disable_scene_info\(\).*?\"JitterDisableSceneInfo\".*?get_jitter_disable_post_scene_info\(\).*?\"JitterDisablePostSceneInfo\"")
    color = h.find(r"get_post_main_target_d3d12\(\).*?\"PostMainTarget\".*?get_hdr_target_d3d12\(\).*?\"HDRTarget\"")
    selection = c.find(r"RenderLayer::find_all_scene_layers\(\).*?\"via.render.layer.Scene\".*?find_fully_rendered_scene_layers\(\).*?is_fully_rendered\(\).*?get_view_id\(\)")
    h.find(r"is_fully_rendered\(\) const\s*\{\s*return is_enabled\(\) && get_mirror\(\) == nullptr && has_main_camera\(\)")
    c.find(r"camera_names\s*=\s*\{.*?\"MainCamera\".*?name\.starts_with\(camera_name\)")
    # These original files constrain the scope and negative evidence. Never infer
    # that a currently commented DX11 hook exports ordinary game-guide data.
    dx11 = Evidence(src,"src/D3D11Hook.cpp")
    dx11.find(r"/\*if \(d3d11->m_set_render_targets_hook == nullptr\).*?SetRenderTargets.*?\*/")
    for path in ("shared/sdk/renderer/RenderResource.hpp","include/reframework/API.hpp","src/mods/vr/D3D11Component.cpp","src/mods/VR.hpp"):
        src.text(path)
    fields=[field(c,"motion","algorithm",motion,"engine-target:VelocityTarget",95,
                  unknown=["format","scale/sign/direction","jitter inclusion","coverage","frame association","resource lifetime/synchronization"]),
            field(c,"depth","algorithm",depth,"engine-target:DepthStencilTex",95,
                  unknown=["Z direction","format","view geometry","same output/frame","resource lifetime/synchronization"]),
            field(h,"camera","algorithm",camera,"engine-sceneinfo:current-and-old-view-projection",95,
                  unknown=["matrix convention","association with selected M/D","ordinary render timing"]),
            field(c,"camera","hint",jitter,"engine-sceneinfo:jitter-disabled-variants",92,
                  unknown=["numeric jitter","units/sign/offsets","applicable stages"]),
            field(h,"color","hint",color,"engine-target:PostMainTarget/HDRTarget",90,
                  unknown=["HUD exclusion","color space","final target association"]),
            field(c,"scene_selection","algorithm",selection,"engine-visible-scene-layer-enumeration",95,
                  source_conditions=["enabled","no mirror","main camera name prefix","sort by view ID"],
                  nexus_gate=False)]
    yield row("reframework-reengine-scene-layer","RE Engine native Scene layer and D3D12 resource access",
              "Engine-specific reflection exposes named native resources; no exported direct guide ABI or ordinary DX11 acquisition is established. Layouts vary by game/TDB.",
              "via.render.layer.Scene",[license.path,h.path,c.path,"shared/sdk/renderer/RenderResource.hpp","include/reframework/API.hpp",dx11.path,"src/mods/vr/D3D11Component.cpp"],fields,api="dx12")
    history = vr.find(r"VR::on_pre_scene_layer_update\(.*?if \(!is_hmd_active\(\)\).*?m_disable_temporal_fix.*?m_scene_layer_data.*?VR::on_scene_layer_update\(.*?if \(!is_hmd_active\(\)\).*?m_disable_temporal_fix.*?old_view_projection_matrix\s*=\s*d\.view_projection_matrix")
    yield row("reframework-reengine-vr-camera-history","RE Engine VR camera history callback",
              "VR-specific callbacks preserve prior camera history; not ordinary game TAA replacement or SR execution.",
              "VR temporal fix",[license.path,h.path,c.path,vr.path,"src/mods/VR.hpp"],
              [field(vr,"camera","algorithm",history,"engine-vr:preserve-temporal-view-projection",95,
                     unknown=["ordinary non-VR history association","Nexus consumer","reset"])])
