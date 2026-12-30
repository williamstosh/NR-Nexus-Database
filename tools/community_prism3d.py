"""Read factual Prism3D observations from public source; no upstream code is reused.

Bindings remain learning candidates until Nexus has independently verified scope
and consumption. The upstream program is PolyForm Noncommercial, not MIT.
"""
from __future__ import annotations

import re
from catalog import require

VERSION = 1
PROJECT = "JRDevo/ETS2-ATS-DLAA-DLSS-Injection-Mod"
LICENSE = "PolyForm-Noncommercial-1.0.0"


class Evidence:
    def __init__(self, src, path):
        self.path = path
        self.text = src.text(path)

    def find(self, expression, start=0):
        hit = re.compile(expression, re.M | re.S).search(self.text, start)
        require(hit is not None, f"{self.path}: source evidence changed")
        return hit

    def field(self, role, kind, anchor, value, *, score=85, method=None, words=None, fmt=None, **detail):
        hit=self.find(anchor) if isinstance(anchor,str) else anchor
        result=dict(field=role,kind=kind,score=score,value=value,path=self.path,
                    line=self.text.count("\n",0,hit.start())+1)
        if method is not None:
            result.update(method=method,words=words,format=fmt or 0)
        if detail:
            result["detail"]=detail
        return result


def dxbc_hash(words):
    require(len(words)==4 and all(0<=x<2**32 for x in words),"unexpected DXBC checksum")
    return f"{(words[1]<<32)|words[0]:016x}"


def checksum(header, name):
    hit=header.find(r"\b"+name+r"\s*\[4\]\s*=\s*\{([^}]+)\}")
    words=[int(v,16) for v in re.findall(r"0x([0-9a-fA-F]+)",hit[1])]
    return hit,dxbc_hash(words),[f"{word:08x}" for word in words]


def entry(key, game, files, fields, reason, match, app_id, **details):
    paths=sorted(set([item.path for item in files]+[field["path"] for field in fields]))
    return dict(id=key,game_id=game,name="American Truck Simulator" if game=="american-truck-simulator" else "Euro Truck Simulator 2",
                engine="Prism3D",api="dx11",route="native",license=LICENSE,app_id=app_id,
                paths=paths,reason=reason,match=match,fields=fields,**details)


def extract(src):
    require(src.project==PROJECT,"unexpected Prism3D upstream")
    license=Evidence(src,"LICENSE.md")
    license.find(r"PolyForm Noncommercial License 1\.0\.0")
    readme=Evidence(src,"README.md")
    ids=readme.find(r"(\d+)\s*=\s*ETS2,\s*(\d+)\s*=\s*ATS")
    ets,ats=ids[1],ids[2]
    engine=Evidence(src,"docs/DEVELOPMENT.md")
    engine.find(r"Prism3D engine, DirectX 11\.1")
    header=Evidence(src,"src/game_taa.h")
    inject=Evidence(src,"src/inject.cpp")
    capture=Evidence(src,"docs/CAPTURE_FINDINGS.md")
    motion=Evidence(src,"src/motion_vectors.cpp")
    dlaa=Evidence(src,"src/scene_dlaa.cpp")
    integration=Evidence(src,"docs/DLAA_INTEGRATION.md")
    # Match the actual checksum interpretation and shader identity connection,
    # not a draw index in the author's captured frame.
    header.find(r"b\[4\s*\+\s*4\s*\*\s*i\]")
    resolve,resolve_id,resolve_full=checksum(header,"kResolvePs")
    compress,compress_id,compress_full=checksum(header,"kCompressPs")
    inject.find(r"ChecksumIs\(code,\s*len,\s*GameTaa::kCompressPs\)")
    inject.find(r"ChecksumIs\(code,\s*len,\s*GameTaa::kResolvePs\)")
    header.find(r"ATS flat 3840x2160")
    inject.find(r"amtrucks\.exe")
    color_draw=inject.find(r"void TaaOnCompress\(")
    color=inject.find(r"PSGetShaderResources\(0,\s*1,\s*&v\)", color_draw.start())
    inject.find(r"d\.Format\s*!=\s*DXGI_FORMAT_R16G16B16A16_FLOAT",color.start())
    resolve_draw=inject.find(r"void TaaOnResolve\(")
    require(color.start()<resolve_draw.start(),"unexpected pre-TAA resource scope")
    capture_scope=dict(upstream_capture="ATS flat DX11",resolution=[3840,2160],source_only=True,
                       license_reuse="factual-reference-only",nexus_consumption="unverified")
    colors=[inject.field("color","binding",color,"srv",score=90,method="shader.srv",words=[0],fmt=10,
                         semantic="raw-lit-HDR-before-TAA-compression",**capture_scope),
            header.field("shader_identity","algorithm",compress,"DXBC checksum first two little-endian dwords",
                         full_checksum=compress_full,**capture_scope)]
    yield entry("ats-pre-taa-color","american-truck-simulator",[readme,engine,header,inject],colors,
                "The upstream flat ATS capture identifies the pre-compression lit color at a specific shader input.",
                {"stage":"ps","shader":{"algorithm":"dxbc-digest64-le","hash":compress_id},"pass":"scene"},
                ats,executables=["amtrucks.exe"])
    inject.find(r"OMGetRenderTargets\(2,\s*rtv,\s*nullptr\)",resolve_draw.start())
    cb=inject.find(r"PSGetConstantBuffers1\(0,\s*1,\s*&cb,\s*&first,\s*&num\)",resolve_draw.start())
    inject.find(r"off\s*=\s*first\s*\*\s*16u",cb.start())
    offsets=header.find(r"jx\s*=\s*cb\[(\d+)\],\s*jy\s*=\s*cb\[(\d+)\],\s*tw\s*=\s*cb\[(\d+)\],\s*th\s*=\s*cb\[(\d+)\]")
    a,b,c,d=[4*int(v) for v in offsets.groups()]
    fields=[header.field("dimensions","binding",offsets,"float2",score=90,method="shader.cbv",words=[0,c,d],
                         units="pixels",bound_range_bytes_per_constant=16,**capture_scope),
            header.field("jitter","algorithm",offsets,"normalized-viewport-shift",
                         slot=0,byte_offsets=[a,b],units="uv",conversion="scale by target dimensions",
                         nexus_sign="unverified",**capture_scope),
            inject.field("pass","algorithm",resolve_draw,"two-target-TAA-resolve",
                         outputs=2,format="RGBA16F",**capture_scope),
            header.field("shader_identity","algorithm",resolve,"DXBC checksum first two little-endian dwords",
                         full_checksum=resolve_full,**capture_scope)]
    yield entry("ats-taa-resolve","american-truck-simulator",[readme,engine,header,inject],fields,
                "The source describes the observed resolve and its CB0 values; the Nexus jitter sign and real consumption are not yet verified.",
                {"stage":"ps","shader":{"algorithm":"dxbc-digest64-le","hash":resolve_id},"pass":"taa"},
                ats,executables=["amtrucks.exe"])

    tested=capture.find(r"ETS2 ([0-9.]+), flat, DX11")
    dimensions=capture.find(r"(\d+)x(\d+) window,.*?scene renders at \*\*(\d+)x(\d+)\*\*")
    scope=dict(upstream_capture="ETS2 flat DX11",game_build=tested[1],source_only=True,
               render_size=[int(dimensions[3]),int(dimensions[4])],output_size=[int(dimensions[1]),int(dimensions[2])],
               nexus_consumption="unverified",license_reuse="factual-reference-only")
    main=capture.find(r"Main G-buffer.*?RT0\.\.2.*?R16G16B16A16_FLOAT.*?RT3.*?R16G16B16A16_UINT.*?D32_FLOAT_S8X24_UINT")
    reversed_z=capture.find(r"Reversed-Z.*?Depth cleared to 0\.0.*?GREATER")
    layers=motion.find(r"float lo\s*=\s*cabin\s*\?\s*([\d.]+)\s*:\s*([\d.]+);\s*float hi\s*=\s*cabin\s*\?\s*([\d.]+)\s*:\s*([\d.]+);")
    no_srv=capture.find(r"Scene depth has no SRV bind")
    depth_view=dlaa.find(r"sd\.Format\s*=\s*DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS")
    dlaa.find(r"DXGI_FORMAT_R32G8X24_TYPELESS,\s*D3D11_BIND_SHADER_RESOURCE",depth_view.start())
    dlaa.find(r"depthInverted=\*/true")
    mvp=capture.find(r"v4\.\.v7.*?full MVP")
    integration.find(r"Prism3D has no velocity buffer")
    motion.find(r"MVP_prev.*?inverse\(MVP_cur")
    motion.find(r"CandidateRecord::Record\(")
    fields=[capture.field("pass","algorithm",main,"main-G-buffer-layout",targets=["RGBA16F","RGBA16F","RGBA16F","RGBA16_UINT"],
                          depth="D32_FLOAT_S8X24_UINT",**scope),
            capture.field("depth","algorithm",reversed_z,"reversed-Z",clear=0,comparison="GREATER",**scope),
            motion.field("depth","algorithm",layers,"partitioned-viewport-depth",
                         cabin=[float(layers[1]),float(layers[3])],world=[float(layers[2]),float(layers[4])],**scope),
            capture.field("depth","algorithm",no_srv,"depth-target-without-SRV",
                          typeless_copy="R32G8X24_TYPELESS",**scope),
            dlaa.field("depth","algorithm",depth_view,"read-typeless-depth-plane",
                        view="R32_FLOAT_X8X24_TYPELESS",ngx_format="R32_FLOAT",values="unchanged",**scope),
            capture.field("camera","algorithm",mvp,"per-draw-MVP-rows",
                          stage="vs",slot=0,byte_range=[64,127],bound_range_bytes_per_constant=16,**scope),
            motion.field("motion","algorithm",r"MVP_prev.*?inverse\(MVP_cur","reconstruct-current-clip-to-previous-clip",
                         native_vectors=False,output="derived-motion",**scope),
            integration.field("motion","algorithm",r"Prism3D has no velocity buffer","no-native-velocity-buffer-in-observed-path",
                              **scope)]
    yield entry("ets2-flat-scene-guides","euro-truck-simulator-2",[readme,engine,capture,motion,dlaa,integration],
                fields,"The source's flat ETS2 capture and implementation describe depth and reconstructed motion; no native velocity binding is claimed.",
                dict(stage="ps",pass_kind="scene"),ets)
