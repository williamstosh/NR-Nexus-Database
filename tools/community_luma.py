# SPDX-License-Identifier: LicenseRef-Luma-NonCommercial
# Adapted from Luma Framework, Copyright (c) 2024+ Filippo Tarpini.
# Source, changes and conditions: THIRD_PARTY_NOTICES.md, sources/luma-license.md.
"""Extract Luma's original shader observations separately from replacement effects.

Read source only. Do not compile the project or treat a replacement shader's inputs,
a texture allocation or an upscaler's converted inputs as native game views.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import unicodedata

import upstream_luma

VERSION = 2
LICENSE = "LicenseRef-Luma-NonCommercial"
GAMES = "Source/Games/"
HASH = "Source/Core/includes/shaders.h"
CORE = "Source/Core/core.hpp"
ENGINES = {"Unity Engine": "Unity", "Unreal Engine": "Unreal Engine"}
TRANSLATED = {"Borderlands 2 and The Pre-Sequel", "Mass Effect", "Medal of Honor Airborne", "The Witcher 2"}
GROUPS = {"_Generic Mod", "_Template", "BioShock Series", "Call of Duty DX11",
          "Borderlands 2 and The Pre-Sequel", "Shenmue I & II", *ENGINES}
STAGE = {"pixel": "ps", "compute": "cs"}
HEX = r'(?:0[xX]([a-fA-F0-9]{1,8})[uUlL]*\b|(?:std::)?stoul\(\s*"([a-fA-F0-9]{1,8})"\s*,\s*(?:nullptr|0)\s*,\s*16\s*\))'
COMMENTS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/')
EXTERNAL = re.compile(r"(?i)(?:^|/)(?:external|decompiler|renodx|third.party|vendor)/"
                      r"|/(?:xxhash|stretchy_buffer|smaa(?:_.*)?|xegtao\w*|gtvbao|fxaa|aces|darktableucs|macLeodBoynton)\.\w+$")


def slug(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.replace("'", "")).strip("-")


def game_id(name):
    if name in GROUPS:
        return None
    key = slug(name)
    return {"the-bridge-curse-road-to-salvation": "the-bridge-curse",
            "lost-records-bloom-and-rage": "lost-records", "resident-evil-4-remake": "resident-evil-4"}.get(key, key)


def _id(*parts):
    full = "-".join(map(slug, parts))
    if len(full) > 80:
        return full[:68].rstrip("-") + "-" + sha256(full.encode()).hexdigest()[:10]
    return full


def clean(text):
    """Retain source line numbers and ignore comments, disabled and development-only branches."""
    text = COMMENTS.sub(lambda m: m[0] if m[0].startswith('"') else "\n" * m[0].count("\n"), text)
    stack = []
    lines = []
    for line in text.split("\n"):
        if directive := re.match(r"\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)", line):
            op, condition = directive[1], directive[2].strip()
            if op in ("if", "ifdef", "ifndef"):
                excluded = condition in {"0", "false", "DEVELOPMENT", "_DEBUG", "DEBUG", "defined(_DEBUG)"}
                stack.append(excluded if op != "ifndef" else False)
            elif stack and op == "endif":
                stack.pop()
            elif stack and op in ("elif", "else"):
                stack[-1] = False
            line = ""
        lines.append("" if any(stack) else line)
    return "\n".join(lines)


class File:
    def __init__(self, path, raw):
        self.path = path
        self.code = clean(raw)
        self.newlines = [i for i, c in enumerate(self.code) if c == "\n"]

    def line(self, pos):
        return bisect_right(self.newlines, pos) + 1

    def field(self, pos, field, kind, score, value, **kw):
        return dict(field=field, kind=kind, score=score, value=value, path=self.path,
                    line=self.line(pos), **kw)


def record(name, key, paths, reason, match, fields, *, engine=None, api="dx11", **extra):
    paths = sorted(set(paths) | {field["path"] for field in fields})
    translated = name in TRANSLATED
    if translated:
        match["scope_api"] = "DX11 objects emitted by dgVoodoo. Original game bytecode differs."
    return dict(id=_id(name, key), game_id=game_id(name), name=name, engine=engine or ENGINES.get(name),
                api=api, route="dgvoodoo" if translated else "native", license=LICENSE,
                authors=["Filippo Tarpini", "Luma Framework"],
                paths=paths, reason=reason, match=match, fields=fields, **extra)


def _numbers(text):
    literal = r'|Shader::Hash_StrToNum\("([a-fA-F0-9]{8})"\)'
    return tuple(dict.fromkeys((n or string or name).lower().zfill(8)
                               for n, string, name in re.findall(HEX+literal, text)))


def _pass(label):
    key = slug(re.sub(r"^(?:(?:pixel_)?shader_hashes_|shader_hash_|shader|k(?=[A-Z]))", "", label, flags=re.I))
    for pattern, tag in [(r"taau", "taau"), (r"^(?:taa|postaa-taa|temporalaa|temporal-resolve-pass|taascope|taa-resolve|pixel-shader-hash-aa-resolve)$", "taa"),
                         ("fxaa", "fxaa"), ("smaa", "smaa"), ("tonemap", "tonemap"),
                         ("motionvector", "motion-vectors"), ("motionblur", "motion-blur")]:
        if re.search(pattern, key):
            return tag
    return key or "draw"


@dataclass(frozen=True)
class Pass:
    label: str
    stage: str
    hashes: tuple
    path: str
    line: int

    def match(self, algorithm):
        hashes = [{"algorithm": algorithm, "hash": h} for h in self.hashes]
        return {"stage": self.stage, "pass": _pass(self.label),
                **({"shader": hashes[0]} if len(hashes) == 1 else {"shaders": hashes}),
                "signature_line": self.line}


class Shaders:
    """Resolve C++ initializer lists, emplace calls, single hash constants and stage tests."""
    def __init__(self, files):
        self.table = {}
        self.scalars = {}
        for f in files:
            for m in re.finditer(r'\b(\w+)\s*=\s*(?:' + HEX + r'|Shader::Hash_StrToNum\("([0-9a-fA-F]{8})"\))', f.code):
                self.scalars[m[1]] = ((m[2] or m[3] or m[4]).lower().zfill(8), f.path, f.line(m.start()))
            for m in re.finditer(r"\bShaderHashesList(?:<[^;>]+>)?\s+(\w+)\s*=?\s*\{([^;]*?)\}\s*;", f.code):
                for stage in re.finditer(r"\.(pixel|compute)_shaders\s*=\s*\{([^}]*)\}", m[2]):
                    self.add(f, m[1], stage[1], stage[2], m.start(2) + stage.start())
            for m in re.finditer(r"\b(\w+)\.(pixel|compute)_shaders\s*(?:=\s*\{([^}]*)\}|"
                                 r"\.(?:emplace|insert)\(([^;]+)\)\s*;)", f.code):
                self.add(f, m[1], m[2], m[3] or m[4], m.start())
            for m in re.finditer(r"\b(\w+_pass)\s*(?:=\s*)?\{([^{};]*?)\}", f.code):
                if stage := re.search(r"shader_stage::(pixel|compute)", m[2]):
                    self.add(f, m[1], stage[1], m[2], m.start())

    def add(self, file, name, stage, body, pos):
        stage = STAGE[stage]
        numbers = _numbers(body)
        if not numbers:
            return
        old = self.table.get((name, stage))
        if old and old.path == file.path:
            numbers = tuple(dict.fromkeys(old.hashes + numbers))
            line = old.line
        else:
            line = file.line(pos)
        self.table[name, stage] = Pass(name, stage, numbers, file.path, line)

    def resolve(self, f, condition, stage, pos):
        if re.search(r"&&\s*false\b|\bfalse\s*&&|!\s*[\w.]*\.Contains\(", condition):
            return None
        signatures = []
        for m in re.finditer(r"\b(?:\w*hashes|original_shader_hashes)\.Contains\(\s*(?:\w+::)*(\w+)"
                             r"(?:\s*,\s*(?:\w+::)*(pixel|compute))?\s*\)", condition, re.I):
            if m[2] and STAGE.get(m[2]) != stage:
                continue
            if key := self.table.get((m[1], stage)):
                signatures.append(key)
            elif m[2] and m[1] in self.scalars:
                h, p, line = self.scalars[m[1]]
                signatures.append(Pass(m[1], stage, (h,), p, line))
            elif m[2] and (numbers := _numbers(m[1])):
                signatures.append(Pass("draw", stage, numbers, f.path, f.line(pos)))
        if m := re.search(r"\b(ps|cs)\s*(==|!=)\s*0x([A-Fa-f0-9]{8})\b", condition):
            if m[1] == stage and (m[2] == "==" or "break" in condition):
                signatures.append(Pass("draw", stage, (m[3].lower(),), f.path, f.line(pos)))
        return signatures[0] if len(set(signatures)) == 1 else None


def _role(name):
    """Limit role inference to the resource that actually receives the getter."""
    name = name.lower().replace("_", "")
    if re.search("dummy|mask|til(e|ed)|noise|debug|luminance|normal|stencil|shadow|exposure|lut|downsample|blur|fixup|indirect", name):
        return None
    if re.search("history|previousscene|prevscene|prevcolor", name):
        return "history"
    if "depth" in name:
        return "depth"
    if re.search("velocity|motion|mvs|^(?:srv)?mv(?:srv|res|resource)?$", name):
        return "motion"
    if re.search("scene|color|colour", name):
        return "color"
    return None


GET = re.compile(r"\b(PSGetShaderResources|CSGetShaderResources|CSGetUnorderedAccessViews|OMGetRenderTargets)"
                 r"\(\s*(\d+|\w+\.size\(\)|ARRAYSIZE\(\w+\)|D3D11_SIMULTANEOUS_RENDER_TARGET_COUNT)\s*,\s*([^;]+?)\)\s*;")
SINK = re.compile(r"\b(\w+)(?:\[(\d+)\])?\s*->\s*GetResource\(\s*&?([\w.:]+?)(?:\.put\(\))?\s*\)")
SCOPE = re.compile(r'"(?:\\.|[^"\\])*"|[{}]|\bif\s*\((?:ps|cs)\s*!=\s*0x\w+\)\s*break\s*;')


def _calls(f):
    # A getter belongs to the enclosing shader branch, never to an earlier sibling.
    conditions = []
    pos = 0
    events = iter(SCOPE.finditer(f.code))
    event = next(events, None)
    for call in GET.finditer(f.code):
        while event and event.start() < call.start():
            if event[0] == "{":
                opening = f.code.rfind(";", pos, event.start())
                if opening >= pos:
                    pos = opening+1
                header = f.code[pos:event.start()].strip()
                conditions.append((header if re.search(r"\bif\s*\(", header) else "", pos))
                pos = event.end()
            elif event[0] == "}":
                if conditions:
                    conditions.pop()
                pos = event.end()
            elif event[0].startswith("if") and conditions:
                conditions[-1] = (event[0], event.start())
                pos = event.end()
            event = next(events, None)
        yield call, tuple(reversed(conditions))


def _slots(f, call):
    getter, first, args = call.groups()
    is_rtv = getter.startswith("OM")
    if is_rtv:
        dest = args.partition(",")[0]
        base, count = 0, first
    else:
        count, _, dest = args.partition(",")
        if not first.isdecimal() or not dest:
            return
        base = int(first)
    dest = re.sub(r"reinterpret_cast<[^>]+>\((.*?)\)", r"\1", dest.strip())
    name = re.fullmatch(r"&?(?:[\w.]+[.:]+)?(\w+)(?:\.put\(\)|\.data\(\)|\[0\])?", dest)
    if not name:
        return
    target = re.sub(r"\.(?:put|data)\(\)$", "", dest).split(".")[-1].strip("&").split("[")[0]
    limit = int(count) if count.isdecimal() else 128
    attr = "rtv" if is_rtv else "uav" if "Unordered" in getter else "srv"
    # Stop at a rebind or a fresh query of the same variable. SR paths can
    # validate inputs and set up dispatch resources before resolving the views.
    body = f.code[call.end():call.end()+12000]
    # A local view dies at the end of its scope. A device member can still
    # be queried in a later callback, as in Watch Dogs 2's saved scene RTV.
    if "." not in re.sub(r"\.(?:put|data)\(\)$", "", dest):
        depth = 0
        for token in SCOPE.finditer(body):
            if token[0] == "{":
                depth += 1
            elif token[0] == "}":
                if not depth:
                    body = body[:token.start()]
                    break
                depth -= 1
    for next_get in GET.finditer(body):
        if re.search(r"\b" + re.escape(target) + r"\b", next_get[3]):
            body = body[:next_get.start()]
            break
    if bound := re.search(r"\b(?:PS|CS)SetShaderResources\(|\bOMSetRenderTargets\(|\bCSSetUnorderedAccessViews\(", body):
        body = body[:bound.start()]
    if end := re.search(r"\b(?:else\s+)?if\b[^\n;]*\.Contains\(|\bcase\s+\w+\s*:", body):
        body = body[:end.start()]
    seen = set()
    for sink in SINK.finditer(body):
        if sink[1] != target:
            continue
        index = int(sink[2] or 0)
        if index >= limit or index in seen:
            continue
        seen.add(index)
        yield attr, base + index, sink[3].split(".")[-1].split("::")[-1], call.end() + sink.start(), target
    if not seen and count == "1" and _role(target):
        yield attr, base, target, None, target


def _scalar(shaders, name, stage, label):
    if name in shaders.scalars:
        h, path, line = shaders.scalars[name]
        return Pass(label, stage, (h,), path, line)


def _branch(name, main, f, call, conditions, shaders):
    """Follow helper calls only when the shader test and dispatch are both present."""
    stage = "cs" if call[1].startswith("CS") else "ps"
    body = main.code
    if name == "Final Fantasy VII Remake" and stage == "ps":
        if (re.search(r"\{\s*shader_hashes_TAA,\s*&OnDraw_TAA\s*\}", body) and
                "OnDraw_TAA(" in body[max(0, call.start()-2400):call.start()]):
            yield shaders.table.get(("shader_hashes_TAA", stage))
            return
    if name == "Mafia III" and stage == "ps" and any("if (do_dlss)" in expr for expr, _ in conditions):
        for label in ("shader_hashes_TAA", "shader_hashes_PreTAACopy"):
            if re.search(r"\.Contains\("+label+r"\)[^;]+do_dlss\s*=\s*true", body):
                yield shaders.table.get((label, stage))
        return
    if name == "Mafia Definitive Edition":
        if ("!original_shader_hashes.Contains(shader_hashes_AA)" in body and
                "ReadResolveInput(" in body and stage == "ps" and "aa_auto_slots" in f.code[call.end():call.end()+1000]):
            yield shaders.table.get(("shader_hashes_AA", stage))
        return
    if name == "Quantum Break" and f.path.endswith("/Upscaling.cpp"):
        for helper, label in (("CaptureClipDepthFromLinearizationPass", "depth_linearization_pass"),
                              ("CaptureMotionVectors", "history_reprojection_pass"),
                              ("RunTemporalResolve", "temporal_resolve_pass")):
            if (helper+"(" in body and "QuantumBreakUpscaling::"+label in body and
                    re.search(r"\b"+helper+r"\([^{}]*\)\s*\{", f.code[:call.start()][-1700:])):
                yield shaders.table.get((label, stage))
        return
    if name == "Mass Effect Andromeda" and stage == "cs" and "ReplaceTAAResolve(" in body[max(0, call.start()-1500):call.start()]:
        if "return ReplaceTAAResolve(" in body and "original_shader_hashes.compute_shaders[0]" in body:
            for label in ("shader_hashes_taa_resolve", "shader_hashes_taa_resolve_dof"):
                if label + ".Contains(compute_hash," in body:
                    yield shaders.table.get((label, stage))
        return
    if name == "The Wolf Among Us Remastered" and stage == "ps" and "TryDrawDLSS(" in body[max(0, call.start()-1500):call.start()]:
        if "is_aa_resolve && TryDrawDLSS(" in body and ".Contains(pixel_shader_hash_aa_resolve," in body:
            yield _scalar(shaders, "pixel_shader_hash_aa_resolve", stage, "taa")
        return
    for cond, pos in conditions:
        if not cond:
            continue
        if name == "Far Cry 5" and "if (FC5::IsTemporalResolve(hashes))" in cond and stage == "ps":
            for key in ("ShaderTAA", "ShaderTAAScope"):
                if "hashes.Contains("+key+", reshade::api::shader_stage::pixel)" in body:
                    yield _scalar(shaders, key, stage, "taa")
            return
        if name == "The Wolf Among Us Remastered" and "if (is_linear_depth_pass)" in cond and stage == "ps":
            if ".Contains(pixel_shader_hash_linear_depth," in body:
                yield _scalar(shaders, "pixel_shader_hash_linear_depth", stage, "linear-depth")
            return
        if ".Contains(" in cond or re.search(r"\b(ps|cs)\s*[!=]=", cond):
            key = shaders.resolve(f, cond, stage, pos)
            if key and name == "Sekiro" and key.label == "draw":
                label = "depth" if "depth_res.put()" in f.code[call.end():call.end()+450] else "taa"
                key = Pass(label, stage, key.hashes, key.path, key.line)
            yield key
            return


def _view(f, pos, field, kind, slot, direct, **detail):
    return f.field(pos, field, "binding", 96 if direct else 85, kind,
                   method="shader." + ("output" if field == "pass" else kind),
                   words=[slot], format=0, detail=detail or {"access": "bound-view"})


def _views(name, f, key, call, direct):
    for kind, slot, sink, sink_pos, target in _slots(f, call):
        field = _role(sink)
        info = {}
        if sink_pos:
            info["resource_line"] = f.line(sink_pos)
        if field == "motion":
            info["scope"] = "Bound resource only. Check encoding, coverage and frame ownership."
            if "object" in sink:
                info["scope"] = "Object velocity. Camera reprojection still required."
        if name == "Quantum Break" and "temporal_resolve_depth" in sink:
            info["scope"] = "Resolve-side fallback when the cached clip depth is unavailable or mismatched."
        if name == "The Wolf Among Us Remastered" and field == "depth" and key.label in ("linear-depth", "taa"):
            # The copy uses a float2 surface. The units and channel semantics
            # are not documented sufficiently to feed device-Z consumers.
            info["scope"] = "Scene linear depth. Channel meaning and scale require separate verification."
            yield f.field(call.start(), "depth", "binding", 90, kind+".linear", method="shader."+kind,
                          words=[slot], format=0, detail=info)
            if (kind == "rtv" and "dsv.put()" in call[0] and
                    "dsv->GetResource(game_device_data.scene_depth_resource.put())" in f.code[call.end():call.end()+480]):
                yield f.field(call.start(), "depth", "binding", 91, "dsv", method="shader.dsv", words=[0], format=0,
                              detail={"scope": "The accompanying depth-stencil target carries scene depth."})
            continue
        if name == "Mafia III" and key.label in ("shader_hashes_TAA", "shader_hashes_PreTAACopy"):
            direct = False
            info["scope"] = "First TAA only or copy after the near fog mask. The game also resolves partial views."
        if kind == "rtv" and field in {"depth", "motion", "history"}:
            yield f.field(call.start(), field, "binding", 90, "rtv", method="shader.rtv", words=[slot], format=0,
                          detail=dict(info, scope="Read the rendered attachment after its producer completes."))
            continue
        if kind == "srv":
            if not field:
                continue
            if "stencil" in target.lower():
                info["scope"] = "Stencil SRV identifies a depth allocation. A depth-compatible view is required."
                yield f.field(call.start(), field, "algorithm", 90, "depth-from-stencil-resource",
                              detail=dict(info, srv=slot))
                continue
            yield _view(f, call.start(), field, kind, slot, direct and bool(sink_pos), **info)
        elif field in {"depth", "motion", "history"}:
            yield _view(f, call.start(), field, kind, slot, direct and bool(sink_pos), **info)
        elif field == "color" or re.search("output|resolved|taa|target|res_u2|resource_out", sink, re.I):
            yield _view(f, call.start(), "pass", kind, slot, direct and bool(sink_pos), **info)


def _extras(name, main, files, shaders, direct, groups):
    body = main.code
    if name == "Middle-earth Shadow of War" and "original_shader_hashes.Contains(shader_hashes_TAA)" in body:
        branch = re.search(r"if\s*\(is_has_vel\)\s*\{([^{}]+)\}\s*else\s*\{([^{}]+)\}", body)
        out = re.search(r"OMGetRenderTargets\(1,\s*rtv.put\(\),\s*nullptr\);\s*[^;]*;\s*rtv->GetResource\(resource_rt", body)
        if (branch and "original_shader_hashes.pixel_shaders[0] == shader_hash_TAA;" in body
                and "PSGetShaderResources(0, srvs.size(), srvs.data())" in body):
            for i, constant in enumerate(("shader_hash_TAA", "shader_hash_TAA_no_velocity"), 1):
                key = _scalar(shaders, constant, "ps", "taa" if i == 1 else "taa-no-velocity")
                if not key:
                    continue
                for m in re.finditer(r"srvs\[(\d+)\]->GetResource\(resource_(mvs|scene).put\(\)\)", branch[i]):
                    field = "motion" if m[2] == "mvs" else "color"
                    groups[key].append(_view(main, branch.start(i)+m.start(), field, "srv", int(m[1]), direct))
                if out:
                    groups[key].append(_view(main, out.start(), "pass", "rtv", 0, direct))
                if i == 2 and "sr_dummy_black_mvs_resource.get()" in body:
                    groups[key].append(main.field(body.index("sr_dummy_black_mvs_resource.get()"), "motion", "blocked", 35,
                                                  "no-velocity-variant", detail={"reason": "Dummy black motion is not a native vector field."}))
        key = shaders.table.get(("shader_hashes_linearize_depth_and_generate_mvs", "cs"))
        depth = re.search(r'CSGetShaderResources\((\d+), 1, srv\.put\(\)\);\s*srv->GetResource\(managed_resources\.resources\["depth"_h\]', body)
        if key and depth and ".Contains(shader_hashes_linearize_depth_and_generate_mvs)" in body:
            groups[key].append(_view(main, depth.start(), "depth", "srv", int(depth[1]), direct))
    if name == "Need for Speed 2016":
        f = files.get("taa_resolve.h")
        if (not f or "GetResolveResources(context)" not in body or "GetResolveVariant(" not in body or
                not all(q in f.code for q in ("CSGetShaderResources(slot, 1,", "CSGetUnorderedAccessViews(slot, 1,"))):
            return
        for label, tag in (("kMainHash", "taa"), ("kDepthOfFieldHash", "taa-dof")):
            key = _scalar(shaders, label, "cs", tag)
            if not key or f"hashes.Contains({label}, reshade::api::shader_stage::compute)" not in f.code:
                continue
            for m in re.finditer(r"resources\.(depth|mvs|color|output|history)\s*=\s*GetCompute(Shader|UnorderedAccess)Resource"
                                 r"\(context,\s*(\d+)\)", f.code):
                field = {"mvs": "motion", "output": "pass"}.get(m[1], m[1])
                attr = "srv" if m[2] == "Shader" else "uav"
                groups[key].append(_view(f, m.start(), field, attr, int(m[3]), direct))
    if name == "Mafia Definitive Edition" and (key := shaders.table.get(("shader_hashes_AA", "ps"))):
        if "!original_shader_hashes.Contains(shader_hashes_AA)" in body and "PSGetShaderResources(0, ARRAYSIZE(srvs)" in body:
            for slot, role, target in (("slot", "color", "source_color"), ("mv_slot", "motion", "motion_vectors")):
                m = re.search(r"\b"+slot+r"\s*=\s*game_device_data\.aa_auto_slots\s*\?\s*(\d+)\s*:", body)
                if m and re.search(r"ReadResolveInput\(srvs\["+slot+r"\][^;\n]+" + target, body):
                    groups[key].append(_view(main, m.start(), role, "srv", int(m[1]), direct,
                                             scope="Automatic variant. Preserve manual slot overrides and validate dimensions."))
    if name == "Fallout 4" and (key := shaders.table.get(("shader_hashes_TAA", "ps"))):
        cb = re.search(r"PSGetConstantBuffers\((\d+),\s*1,\s*game_device_data\.cb_taa\.put\(\)\)", body)
        x = re.search(r"draw_data\.jitter_x\s*=\s*g_cb_taa_data\[(\d+)\]\s*\*\s*device_data.render_resolution.x\s*\*\s*1\.0f;", body)
        y = re.search(r"draw_data\.jitter_y\s*=\s*g_cb_taa_data\[(\d+)\]\s*\*\s*device_data.render_resolution.y\s*\*\s*-1\.0f;", body)
        if (cb and x and y and int(x[1])+1 == int(y[1]) and "buffer == game_device_data.cb_taa" in body
                and "memcpy(&g_cb_taa_data, g_cb_taa_mapped_data" in body and groups.get(key)):
            groups[key].append(main.field(x.start(), "jitter", "binding", 96 if direct else 85, "uv+-",
                                          method="shader.cbv", words=[int(cb[1]), 4*int(x[1])], format=0,
                                          detail={"slot_line": main.line(cb.start()), "y_line": main.line(y.start())}))
    if name == "Final Fantasy XV" and (key := shaders.table.get(("shader_hashes_TAA", "ps"))):
        layout = files.get("includes/native_cbuffers.hpp")
        if ".Contains(shader_hashes_TAA)" not in body or "taa_state.Cache(" not in body:
            return
        for role, pat in (("pass", r"taa_state\.render_target_views\[(\d+)\]->GetResource\(taa_output"),
                          ("depth", r"depth_srv\s*=\s*taa_state\.shader_resource_views\[(\d+)\]\.get"),
                          ("motion", r"velocity_srv\s*=\s*taa_state\.shader_resource_views\[(\d+)\]\.get"),
                          ("color", r"\btaa_state\.shader_resource_views\[(\d+)\].get\(\), taa_state.render_target_views")):
            if m := re.search(pat, body):
                groups[key].append(_view(main, m.start(), role, "rtv" if role == "pass" else "srv", int(m[1]), direct))
        helper = files.get("includes/sr_helpers.hpp")
        if (layout and helper and "taa_state.constant_buffers[0]" in body and
                "PSGetConstantBuffers(0, 1, taa_cb_buffer.put())" in helper.code and
                re.search(r"struct cbTemporalAA\s*\{\s*float4 g_screenSize;\s*float4 \w+;\s*float4 g_uvJitterOffset;", layout.code)):
            for role, value, offset, member in (("dimensions", "float2", 0, "g_screenSize"),
                                                ("jitter", "uv++", 32, "g_uvJitterOffset")):
                if not all(re.search(r"taa_jitters\."+a+r"\s*=\s*[^;]*g_uvJitterOffset\."+a+
                                     r"\s*\*\s*[^;]*g_screenSize\."+a+";", body) for a in "xy"):
                    continue
                groups[key].append(layout.field(layout.code.index(member), role, "binding", 96 if direct else 85, value,
                                                method="shader.cbv", words=[0, offset], format=0,
                                                detail={"conversion_line": main.line(body.index("taa_jitters.x ="))}))


def _bindings(name, files, algorithm, proof):
    main = files["main.cpp"]
    shaders = Shaders(files.values())
    direct = algorithm == "crc32"
    groups = defaultdict(list)
    for f in files.values():
        for call, conditions in _calls(f):
            for key in _branch(name, main, f, call, conditions, shaders):
                if key:
                    groups[key].extend(_views(name, f, key, call, direct))
    _extras(name, main, files, shaders, direct, groups)
    yield from _markers(name, main, algorithm, proof, groups, shaders)
    for key, fields in groups.items():
        if not fields:
            continue
        # Repeated access to a role at different locations is conditional. Do
        # not convert alternatives into two interchangeable high-scoring reads.
        distinct = {}
        slots = defaultdict(set)
        for field in fields:
            kind = field["field"]
            location = (field.get("method"), tuple(field.get("words", [])), field["value"])
            if field["kind"] == "binding":
                slots[(kind, field["value"])].add(location)
            old = distinct.get((kind, location))
            if old is None or field["score"] > old["score"]:
                distinct[kind, location] = field
        for field in distinct.values():
            if len(slots[field["field"], field["value"]]) > 1:
                field["score"] = min(84, field["score"])
                field["detail"]["scope"] = "Conditional locations. Resolve the active variant before use."
        match = key.match(algorithm)
        if name == "Mafia Definitive Edition" and key.label == "shader_hashes_AA":
            match["pass"] = "taa"
        paths = [main.path, key.path, *proof]
        if name == "Final Fantasy XV" and any(v.get("method") == "shader.cbv" for v in distinct.values()):
            paths.append(files["includes/sr_helpers.hpp"].path)
        if name == "Sekiro":
            match["sequence"] = "Depth prepass then temporal resolve. Carry only the current frame."
        if name == "Far Cry 5":
            match["sequence"] = "Motion producer then temporal resolve. The motion surface is encoded."
        if name == "Project Diva Mega Mix" and key.label == "draw":
            guard = re.search(r"ps_prev\s*==\s*0x([0-9A-F]{8})\s*&&\s*ps\s*==\s*0x"+key.hashes[0], main.code, re.I)
            if guard:
                match["previous_shader"] = {"stage": "ps", "algorithm": algorithm, "hash": guard[1].lower()}
                for item in distinct.values():
                    item["score"] = min(89, item["score"])
        if match["pass"].endswith("-dof"):
            match["scope"] = "Primary layer only. Preserve the additional depth-of-field layer."
        yield record(name, f"{key.stage}-{match['pass']}-{key.hashes[0]}", paths,
                     "Original game shader branch and view access. Resource roles do not imply a decoded or valid frame.",
                     match, list(distinct.values()))


def _algorithms(f):
    """Consumer conventions describe converted inputs, outside the native view matcher."""
    seen = set()
    for m in re.finditer(r"\.(inverted_depth|mvs_jittered|mvs_x_scale|motion_vectors|depth_buffer|source_color|reset|"
                         r"jitter_x|render_width|output_width)\s*=\s*(?!=)([^;{}\n]{1,220}?)[;,]\s*(?=\n|\.\w+\s*=|[}\w])", f.code):
        prop, rhs = m[1], m[2].strip()
        if rhs in {"nullptr", "NULL", "{}", "0", "0.f", "0.0f"}:
            continue
        field, value = {
            "motion_vectors": ("motion", "sr-motion-input"), "depth_buffer": ("depth", "sr-depth-input"),
            "source_color": ("color", "sr-color-input"), "reset": ("reset", "sr-history-reset"),
            "jitter_x": ("jitter", "sr-pixel-jitter"), "render_width": ("dimensions", "render-extent"),
            "output_width": ("dimensions", "output-extent"), "inverted_depth": ("depth", "depth-convention"),
            "mvs_jittered": ("motion", "jitter-convention"), "mvs_x_scale": ("motion", "motion-scale")
        }[prop]
        detail = {}
        if prop in {"inverted_depth", "mvs_jittered"}:
            if rhs in ("true", "false"):
                detail[prop] = rhs == "true"
            else:
                detail["source"] = "runtime settings"
        elif prop in {"mvs_x_scale", "jitter_x", "render_width", "output_width"}:
            partner = prop.replace("x", "y").replace("width", "height")
            rest = f.code[m.end():m.end()+380]
            y = re.search(r"\."+partner+r"\s*=\s*([^;{}\n]{1,220}?)[;,]", rest)
            if not y:
                continue
            detail["paired_line"] = f.line(m.end()+y.start())
            if prop in {"mvs_x_scale", "jitter_x"}:
                pair = (rhs, y[1].strip())
                scales = []
                for axis, expr in zip("xy", pair):
                    term = re.sub(r"\s+|\(float\)|static_cast<float>|[()]", "", expr)
                    if simple := re.fullmatch(r"(-)?(?:device_data\.)?(?:render_resolution\."+axis+
                                             r"|render_"+("width" if axis == "x" else "height")+r"(?:_dlss)?)", term):
                        scales.append(-1 if simple[1] else 1)
                    elif factor := re.search(r"\.m2[01]\*(?:device_data\.)?render_resolution\."+axis+r"\*(-?0\.5)f?", term):
                        scales.append(float(factor[1]))
                if len(scales) == 2:
                    detail["render_extent_multipliers"] = scales
                    if prop == "jitter_x":
                        detail["projection_components"] = ["m20", "m21"]
        elif prop == "reset":
            if rhs in ("false", "true"):
                detail["constant"] = rhs == "true"
            else:
                detail["conditions"] = [label for needle, label in (("force_reset", "explicit-reset"),
                                        ("resiz", "resize"), ("camera_cut", "camera-cut"), ("history", "history-state"))
                                        if needle in rhs.lower()] or ["runtime-state"]
        elif not re.search(r"\b(?:\w*draw\w*|sr_dd|sr_data|dd)\s*$|[,{]\s*$", f.code[max(0, m.start()-45):m.start()], re.I):
            continue
        elif "dummy" in rhs.lower():
            yield f.field(m.start(), field, "blocked", 35, "conditional-dummy-input",
                          detail={"reason": "A black fallback cannot establish native motion when the real surface is absent."})
            continue
        elif prop == "motion_vectors":
            detail["source"] = "converted" if re.search(r"decoded|updated|fixed|generated", rhs, re.I) else "dispatch resource"
        identity = (value, str({k: v for k, v in detail.items() if k != "paired_line"}))
        if identity not in seen:
            seen.add(identity)
            yield f.field(m.start(), field, "algorithm", 83, value, detail=detail)


def _motion(f):
    code = f.code
    # Luma's own decode kernels are not game hashes. Identify the actual
    # transfer operations before attaching a numeric interpretation.
    specs = [
        (("32767.0f / 65535.0f", "0.499f * 0.5f", "motionSample.x > 0.0",
          "DecodeMotionVector(motionSample.xy)", "-screenSpaceDelta * float2(0.5, -0.5)"),
         "ue-packed-velocity", {"channels": "xy", "validity": "positive x", "bias_fraction": [32767, 65535],
                                "divisor": 0.2495, "extent_scale": [-0.5, 0.5],
                                "fallback": "Reproject depth through current-to-previous clip space."}),
        (("velocity.y == 1.0f", "mul(g_motionMatrix", "prevTS.xy - texCoord", "abs(velocity.x) >= 4.0f",
          "velocity.x -= sign(velocity.x) * 4.0f", "velocity * g_screenSize.xy"),
         "camera-or-packed-velocity", {"channels": "xy", "camera_sentinel_y": 1, "response_marker_x": 4,
                                       "units": "UV multiplied by render extent", "direction": "previous minus current",
                                       "order": "Paused frames use zero. Camera sentinel takes precedence over marker removal."}),
        (("objectVelocity.x > 0.5", "floor(objectVelocity.zw * 255.0", "abs(objectCode - cameraCode) > 1.0",
          "(0.5 - objectVelocity.zw) * 128.0"), "camera-and-object-velocity",
         {"channels": "zw", "object_mask": "x above 0.5", "bias": 0.5, "scale": -128,
          "condition": "Override the reprojection only for distinct quantized object codes."}),
        (("round(encoded.a * 3.0)", "quadrant & 2", "quadrant & 1", "mag = encoded.xy", "mag = mag * mag",
          "mag * LumaSettings.GameSettings.RenderRes"), "quadrant-velocity",
         {"channels": "xy", "magnitudes": "squared", "signs": "Rounded alpha times three. Bits 1 and 0 select positive X and Y.",
          "units": "UV multiplied by render extent"}),
        (("InvProjectionMatrix", "CameraSpaceToPreviousProjectedSpace", "currentPos2D.xyz - previousPos2D.xyz",
          "g_unjitteredDepthTex", "g_gBufferVelocityTex"), "camera-space-velocity",
         {"order": "Reconstruct view position, project to previous screen space and combine with G-buffer velocity."}),
    ]
    for tokens, label, detail in specs:
        if all(token in code for token in tokens):
            yield f.field(code.index(tokens[0]), "motion", "algorithm", 91, label, detail=detail)


def _hlsl(name, file, algorithm, proof):
    filename = PurePosixPath(file.path).name
    profile = re.search(r"\.(ps|cs)_\d_\d(?:\.\w+)?\.hlsl$", filename, re.I)
    hashes = tuple(h.lower() for h in re.findall(r"0x([a-fA-F0-9]{8})(?![a-fA-F0-9])", filename))
    if not profile or not hashes or filename.lower().startswith("luma_"):
        return
    fields = []
    for m in re.finditer(r"\b(?:RW)?Texture2D(?:\s*<[^>;\n]+>)?\s+(\w+)\s*:\s*register\(\s*([tu])(\d+)\s*\)", file.code):
        symbol = m[1]
        if re.search(r"normal|grade|grading|curve|correction|mapcube|material|shadow|dof|coc|reflect|bloom|"
                     r"alpha|downsampl|half|ocean|light|envmap|prevdepth|fog|ao_|gbuffer|distort|tile|blur", symbol, re.I):
            continue
        field = _role(symbol)
        if field == "color" and not re.search(r"scene|framecolor|fullcolor|colorbuffer", symbol, re.I):
            continue
        if not field:
            continue
        read = re.search(r"\b"+symbol+r"\s*(?:\.\s*(?:Sample\w*|Load|Gather\w*)\s*\(|\[)", file.code[m.end():])
        if not read:
            continue
        attr = "srv" if m[2] == "t" else "uav"
        fields.append(file.field(m.start(), field, "hint", 78, "replacement-"+attr,
                                 detail={attr: int(m[3]), "access_line": file.line(m.end()+read.start()),
                                         "scope": "Named view sampled in replacement code. Check native bindings independently."}))
    if not fields:
        return
    label = filename.split("0x")[0].rstrip(" _.-") or "shader"
    key = Pass(label, profile[1].lower(), hashes, file.path, 1)
    match = key.match(algorithm)
    match.pop("signature_line")
    match["source"] = "replacement filename"
    yield record(name, f"replacement-{key.stage}-{hashes[0]}-{slug(label)}", [file.path, *proof],
                 "Original signature named by a replacement effect. Register observations belong to the replacement.",
                 match, fields)


def _branches(f, token):
    """Consider only bodies whose positive game guard names this variant."""
    for m in re.finditer(r"if\s*\(([^;{}]*?\b"+re.escape(token)+r"\b[^;{}]*?)\)\s*\{", f.code):
        if re.search(r"\b(?:game_id|game_info\.id|bioshock_game)\s*==\s*(?:\w+::)?"+token+r"\b", m[1]):
            yield m.end(), _block(f.code, m.end())


def _unity(main, token):
    code = main.code
    aspect = re.search(r"if\s*\(game_id != GAME_SHADOWS_OF_DOUBT\)\s*\{\s*"
                       r"texture_format_upgrades_2d_size_filters\s*\|=.*?::SwapchainAspectRatio;", code)
    if aspect:
        yield main.field(aspect.start(), "format-policy", "algorithm", 87, "swapchain-aspect-filter",
                         detail={"enabled": token != "GAME_SHADOWS_OF_DOUBT",
                                 "scope": "Additional 2D texture upgrade criterion, independent of swapchain resolution."})
    for pos, body in _branches(main, token):
        ratio = re.search(r"texture_format_upgrades_2d_custom_aspect_ratios\s*=\s*\{\s*(\d+)\.f\s*/\s*(\d+)\.f", body)
        if ratio and "TextureFormatUpgrades2DSizeFilters::CustomAspectRatio" in body:
            yield main.field(pos+ratio.start(), "format-policy", "algorithm", 88, "custom-aspect-filter",
                             detail={"aspect": list(map(int, ratio.groups())), "scope": "Additional eligible texture aspect ratio."})
        size = re.search(r"texture_format_upgrades_lut_size\s*=\s*(\d+)", body)
        if size and "LUTDimensions::_3D" in body:
            yield main.field(pos+size.start(), "lut", "algorithm", 90, "3d-upgrade",
                             detail={"edge": int(size[1]), "dimensions": 3})
        if token == "GAME_FAR_LONE_SAILS" and "ui_type = '0'" in body and "UI_DRAW_TYPE_HASH).SetDefaultValue(ui_type)" in code:
            yield main.field(pos+body.index("ui_type"), "ui", "algorithm", 84, "ui-draw-default", detail={"mode": 0})
        if token == "GAME_COCOON":
            if grain := re.search(r"ENABLE_FILM_GRAIN\"\s*,\s*'(\d)'", body):
                yield main.field(pos+grain.start(), "post-processing", "algorithm", 86, "film-grain",
                                 detail={"default_mode": int(grain[1])})
        if token == "GAME_POPTLC":
            formats = re.findall(r"texture_upgrade_formats\.emplace\(reshade::api::format::(\w+)\)", body)
            if formats:
                yield main.field(pos+body.index("texture_upgrade_formats.emplace"), "format-policy", "algorithm", 88,
                                 "extra-color-formats", detail={"formats": formats})
            targets = re.search(r"texture_desc\.Width != (\d+) \|\| texture_desc\.Height != (\d+)", body)
            if targets and all(test in body for test in ("ThumbnailGenerateRT", "ScreenshotCaptureRT",
                                                        "DXGI_FORMAT_R16G16B16A16_FLOAT", "MipSlice != 0")):
                yield main.field(pos+targets.start(), "color", "algorithm", 90, "capture-target-transfer",
                                 detail={"thumbnail_extent": list(map(int, targets.groups())), "format": 10, "mip": 0,
                                         "scope": "Only named screenshot and thumbnail targets. The extent guard applies to the thumbnail blit.",
                                         "conversion": "Signal sRGB encoding for the floating-point render target."})
        if token == "GAME_HOLLOW_KNIGHT_SILKSONG":
            if "force_vanilla_swapchain_linear = false" in body and "GAMUT_MAPPING_TYPE_HASH).SetDefaultValue('1')" in body:
                yield main.field(pos+body.index("force_vanilla_swapchain_linear"), "transfer", "algorithm", 88,
                                 "gamma-space-post-processing", detail={"force_linear": False, "gamut_mapping_default": 1})
            if "video_texture" in body and "original_shader_hashes.Contains(shader_hashes_UI_Sprite)" in body:
                decode = re.search(r"shader_hashes_UI_VideoDecode.pixel_shaders.emplace\((.+?)\);", code)
                sprite = re.search(r"shader_hashes_UI_Sprite.pixel_shaders.emplace\((.+?)\);", code)
                read = re.search(r"PSGetShaderResources\((\d+),\s*1,\s*&srv\)", body)
                if (read and decode and sprite and "resource == game_device_data.video_texture" in body and
                        "OMGetRenderTargets(1, &rtv, nullptr)" in body and "rtv->GetResource(&game_device_data.video_texture)" in body):
                    yield main.field(pos+read.start(), "ui", "algorithm", 91, "video-surface-correlation",
                                     detail={"decode_ps": list(_numbers(decode[1])), "decode_rtv": 0,
                                             "sprite_ps": list(_numbers(sprite[1])), "sprite_srv": int(read[1]),
                                             "scope": "Match the saved video decode output to the sprite resource before the video tone-map treatment."})


def _unreal(main, files, token, match, table, pos, tail, ue3):
    code = main.code
    if "post_process_version_override" in match and "post_process_engine_version.source = UE::EngineVersionSource::GameOverride" in code:
        yield table.field(pos, "post-processing", "algorithm", 90, "version-override",
                          detail={"version": match["post_process_version_override"], "scope": "Post-process shaders only."})
    if (re.search(r"UE_GAME_ID\(\w+\),\s*\d+,\s*true\b", tail) and
            "custom_combined_lut_layout = game_info.custom_combined_lut_layout" in code and
            "DeterminePermutationFromBytecode(" in code and "!custom_combined_lut_layout" in code):
        yield table.field(pos, "lut", "algorithm", 88, "custom-combined-layout",
                          detail={"scope": "Skip stock parameter layout checks while identifying the combined LUT."})
    lut = files.get("includes/combine_lut.h")
    if lut and token in {"GAME_SHADOWS_OF_THE_DAMNED", "GAME_GET_EVEN", "GAME_BULLETSTORM"} and "DetectUE3PostProcess(" in code:
        for offset, block in _branches(lut, token):
            use = re.search(r"textures == (0x[\dA-F]+|\d+) && samples == (\d+)", block)
            if not use or "UE3PostProcessPass::Tonemap" not in block:
                continue
            detail = {"texture_mask": int(use[1], 0), "sample_instructions": int(use[2]),
                      "cb0_registers": [int(i) for i in re.findall(r"1ull << (\d+)", block)] or
                                       [int(i) for i in re.findall(r"reads\((\d+)\)", block.partition("return")[0])],
                      "scope": "Required shader characteristics. Additional curve and sampling tests apply."}
            yield lut.field(offset+use.start(), "post-processing", "algorithm", 89, "ue3-tonemap", detail=detail)
            if ue3 and token == "GAME_GET_EVEN" and "SceneDepth.SampleLevel(" in ue3.code:
                if depth := re.search(r"SceneDepth : register\(t(\d+)\);\s*Texture2D<float4> Scene : register\(t(\d+)\);", ue3.code):
                    yield ue3.field(depth.start(), "depth", "algorithm", 90, "ue3-tonemap-inputs",
                                    detail={"device_depth_srv": int(depth[1]), "color_srv": int(depth[2]),
                                            "scope": "Game-specific tonemap permutation, after the UE3 bytecode checks."})
            if ue3 and token == "GAME_BULLETSTORM":
                layout = re.search(r"ColorGradingLUT : register\(t(\d+)\);[^{}]*?cbuffer UberParameters : register\(b(\d+)\)"
                                   r"\s*\{[^}]*?float Exposure : packoffset\(c(\d+)\.y\)", ue3.code)
                if layout and int(layout[3]) in detail["cb0_registers"]:
                    yield ue3.field(layout.start(), "exposure", "algorithm", 90, "ue3-outline-tonemap",
                                    detail={"lut_srv": int(layout[1]), "cb": int(layout[2]),
                                            "exposure_byte_offset": 16*int(layout[3])+4,
                                            "scope": "Outline variant only. Check the game-specific permutation."})
    if lut and token in ("GAME_BORDERLANDS_3", "GAME_TINY_TINAS_WONDERLANDS"):
        if (match.get("post_process_version_override") == "4.20" and "game_id == "+token in lut.code and
                all(t in lut.code for t in ("version == 420 && (game_id == GAME_BORDERLANDS_3", "stage == Stage::Compute && cb0_register_count >= leading_registers + 69",
                    "read_masks[67 + leading_registers] & xy) == xy", "read_masks[68 + leading_registers] & zw) == zw",
                    "read_masks[42 + leading_registers] & yzw) == 0", "read_masks[43 + leading_registers] == 0"))):
            yield lut.field(lut.code.index("version == 420 && (game_id == GAME_BORDERLANDS_3"), "lut", "algorithm", 91,
                            "oak-compute-layout", detail={"stage": "cs", "minimum_cb0_registers_after_prefix": 69,
                            "required_reads": ["67.xy", "68.zw"], "excluded_reads": ["42.yzw", "43.xyzw"],
                            "scope": "Indices are relative to the leading register count."})
    if lut and token == "GAME_GROUNDED" and all(t in lut.code for t in
            ("game_id == GAME_GROUNDED && version == 427 && stage == Stage::Pixel",
             "reg == 66 && mask == D3D10_SB_OPERAND_4_COMPONENT_MASK_Z", "leading_registers == 0 && cb0_register_count == 68",
             "compatible_output_device = tests_grounded_output_device")):
        yield lut.field(lut.code.index("game_id == GAME_GROUNDED"), "lut", "algorithm", 90, "output-device-layout",
                        detail={"stage": "ps", "post_process_version": "4.27", "cb0_registers": 68,
                                "output_device_byte_offset": 66*16+8, "scope": "No prefix. Check the unsigned comparison of output device."})
    if token == "GAME_LITTLE_NIGHTMARES_ENHANCED":
        for start, body in _branches(main, token):
            shader = re.search(r"upgrade_shader_hashes.try_emplace\(0x([0-9a-fA-F]{8}), std::vector<uint8_t>\{\}, std::vector<uint8_t>\{(\d+)\}", body)
            if shader and "enable_hdr && game_info.id == UE::"+token in code:
                yield main.field(start+shader.start(), "format-policy", "algorithm", 88, "hdr-sharpen-upgrade",
                                 detail={"shader_hash": shader[1].lower(), "uav": int(shader[2]), "scope": "HDR enabled only."})
    if token == "GAME_WHAT_REMAINS_OF_EDITH_FINCH":
        hook = re.search(r"game_info\.id == UE::"+token+r"\)\s*UE::RenderTargetPool::DisableGSOverBudgetFreeing", code)
        if hook:
            yield main.field(hook.start(), "resources", "algorithm", 86, "retain-reusable-render-targets",
                             detail={"scope": "Attempt to disable the custom pool's over-budget eviction of reusable targets."})
    camera = files.get("includes/camera_hook.hpp")
    if token == "GAME_ABZU" and camera and all(t in camera.code for t in
            ("game_id != GAME_ABZU", "reference_aspect_ratio = 16.0 / 9.0", "Abzu::max_fov", "max_fov = 100.f",
             "std::tan(vertical_fov * pi_over_360) * float(reference_aspect_ratio)")):
        yield camera.field(camera.code.index("std::tan(vertical_fov * pi_over_360)"), "camera", "algorithm", 87,
                           "vertical-to-horizontal-fov", detail={"reference_aspect": [16, 9], "max_degrees": 100})
    tone = files.get("includes/tonemap.h")
    if token == "GAME_SIFU" and tone and "UE::Tonemap::Patch(" in code:
        for start, body in _branches(tone, token):
            if "++mul_sat_count != 3" in body and "max_zero" in body and "~D3D10_SB_INSTRUCTION_SATURATE_MASK" in body:
                yield tone.field(start+body.index("++mul_sat_count"), "exposure", "algorithm", 87,
                                 "preserve-pre-exposed-highlights", detail={"scope": "The matched third saturated multiply after sharpening keeps a zero floor without clipping highlights."})


def _engine(name, files, raw):
    main = files["main.cpp"]
    ue3_path = "Shaders/Unreal Engine/Luma_Tonemap_UE3.hlsl"
    ue3 = File(ue3_path, raw[ue3_path]) if name == "Unreal Engine" and ue3_path in raw else None
    path = "includes/game_id.h" if name == "Unreal Engine" else "main.cpp"
    if path not in files:
        return
    table = files[path]
    for m in re.finditer(r'\{\s*\{([^{}]+)\}\s*,\s*(?:GameInfo\s*\{|MAKE_GAME_INFO\s*\()\s*"([^"]+)"', table.code):
        title = m[2]
        names = re.findall(r'"([^"]+?\.exe)"', m[1], re.I)
        if not names:
            continue
        bare = [exe for exe in names if not re.search(r"[\\/:]", exe)]
        identity = {"executables": bare} if bare else {}
        match = {"module": slug(name), "identity_line": table.line(m.start())}
        end = table.code.find("\n", m.end())
        rest = table.code[m.end():end if end >= 0 else len(table.code)]
        if name == "Unreal Engine" and "post_process_engine_version_override" in table.code:
            if v := re.search(r"UE_GAME_ID\(\w+\),\s*([1-9]\d{2})", rest):
                # Upstream documents mixed implementations: the camera and
                # the post-processing shaders may target different versions.
                match["post_process_version_override"] = f"{int(v[1])//100}.{int(v[1])%100}"
        if len(bare) != len(names):
            match["scope"] = "Path-specific launchers require the full upstream identity check."
        fields = []
        if variant := re.search(r"\b(GAME_[A-Z0-9_]+)\b", rest):
            fields = list(_unity(main, variant[1]) if name == "Unity Engine" else
                          _unreal(main, files, variant[1], match, table, m.start(), rest, ue3))
        reason = ("Rendering choices attached to the engine module's game-specific branch." if fields else
                  "Game identity from the engine module. Its temporal shader and data layout remain runtime decisions.")
        row = record(title, slug(name), [main.path, table.path], reason, match, fields, engine=ENGINES[name], **identity)
        if name == "Unity Engine" and "GAME_" in rest:
            row["authors"].extend(re.findall(r'"([A-Za-z0-9_-]+)"', rest.split("GAME_", 1)[1]))
        yield row


def _ue_policy(raw, files):
    if upstream_luma.DETECT not in raw:
        return
    policy = upstream_luma.extract(raw)
    main = files["main.cpp"]
    fields = []
    detect = files["includes/shader_detect.hpp"]
    if all(token in detect.code for token in ("index_array[i - 1] - index_array[i - 4] == 3",
            "taa_shader_info.clip_to_prev_clip_start_index = best_start",
            "taa_shader_info.global_buffer_register_index = cbuffer_operand_register.u")):
        pos = detect.code.index("taa_shader_info.clip_to_prev_clip_start_index = best_start")
        fields.append(detect.field(pos, "camera", "algorithm", 89, "clip-to-prev",
                                   detail={"locator": "Inspect the largest constant-buffer declaration and the last run of four consecutive operand indices.",
                                           "layout": "Four float4 registers. The register and start index are shader dependent."}))
    if "global_cb_info.jitter_index = static_cast<int32_t>(index)" in detect.code:
        pos = detect.code.index("global_cb_info.jitter_index = static_cast<int32_t>(index)")
        fields.append(detect.field(pos, "jitter", "algorithm", 81, "view-jitter-index",
                                   detail={"scope": "The global vector index can be absent in different engine versions."}))
    for tag, token in (("motion", "velocity_texture_count++"), ("depth", "depth_texture_count++"),
                       ("color", "color_texture_count++")):
        if token in main.code:
            fields.append(main.field(main.code.index(token), tag, "algorithm", 91, "ue4-taa-resource-classifier",
                                     detail={"scope": "First matching 2D allocation at render extent or larger with matching aspect."}))
    yield record("Unreal Engine", "ue4-taa", [upstream_luma.MAIN, upstream_luma.DETECT],
                 "Reflect a temporal candidate before inferring roles from storage formats and live resource dimensions.",
                 {"pass": "taa", **policy}, fields, engine_version="4")


def _shared(raw):
    base = "Source/Core/"
    common = base+"includes/super_resolution.h"
    for key, path, deps in (
        ("dlss", "dlss/DLSS.cpp", []), ("fsr", "fsr/FSR.cpp", []),
        ("fsr4", "fsr/FSR4.cpp", ["interop/D3D12Interop.cpp"]),
        ("xess", "xess/XeSS.cpp", []), ("sr-bridge", "sr_bridge/SRBridge.cpp", ["sr_bridge/SRBridgeProtocol.h"])):
        if base+path not in raw:
            continue
        f = File(base+path, raw[base+path])
        fields = []
        for role, keyname in (("color", "source_color"), ("motion", "motion_vectors"), ("depth", "depth_buffer"),
                              ("pass", "output_color"), ("jitter", "jitter_x"), ("reset", "reset")):
            if m := re.search(r"(?m)^[^;\n]*=\s*(?!=)[^;\n]*\bdraw_data\."+keyname+r"\b", f.code):
                fields.append(f.field(m.start(), role, "algorithm", 87, "sr-dispatch-"+role))
        dependencies = [common, *(base+d for d in deps)]
        if key == "fsr4" and dependencies[-1] in raw:
            interop = File(dependencies[-1], raw[dependencies[-1]])
            if "D3D12Interop::CopyDepth" in f.code and "DXGI_FORMAT_R32_FLOAT" in interop.code and "bool CopyDepth(" in interop.code:
                fields.append(interop.field(interop.code.index("bool CopyDepth("), "depth", "algorithm", 89,
                                             "shared-depth-copy", detail={"storage_format": 41, "destination": "dx12"}))
        yield record("Luma Framework", key, [f.path]+[d for d in dependencies if d in raw],
                     "Shared SR consumer. Dispatch parameters describe prepared resources rather than original game slots.",
                     {"consumer": key}, fields) | {"game_id": None}


def _bioshock(main, variant):
    code = main.code
    if "swapchain_upgrade_type = SwapchainUpgradeType::scRGB" in code:
        yield main.field(code.index("swapchain_upgrade_type = SwapchainUpgradeType::scRGB"), "format-policy", "algorithm",
                         87, "swapchain-upgrade", detail={"mode": "scRGB"})
    # The Infinite bloom profile is the final else of the two-remaster chain.
    branch = re.search(r"if\s*\(bioshock_game == BioShockGame::BioShock_Remastered\)\s*\{([^{}]*g_bloom_nmips[^{}]*)\}"
                       r"\s*else if\s*\(bioshock_game == BioShockGame::BioShock_2_Remastered\)\s*\{([^{}]*)\}"
                       r"\s*else\s*\{([^{}]*)\}", code)
    group = {"BioShock_Remastered": 1, "BioShock_2_Remastered": 2, "BioShock_Infinite": 3}.get(variant)
    if group and branch:
        body = branch[group]
        count = re.search(r"g_bloom_nmips\s*=\s*(\d+);", body)
        sigmas = {int(i): float(s) for i, s in re.findall(r"g_bloom_sigmas\[(\d+)\]\s*=\s*(\d+(?:\.\d+)?)f?;", body)}
        if count and len(sigmas) == int(count[1]) and set(sigmas) == set(range(len(sigmas))):
            yield main.field(branch.start(group)+count.start(), "post-processing", "algorithm", 88, "bloom-pyramid",
                             detail={"mips": len(sigmas), "base_sigma_by_mip": [sigmas[i] for i in range(len(sigmas))]})
    if variant != "BioShock_Infinite":
        return
    for start, body in _branches(main, variant):
        excluded = re.search(r"texture_upgrade_formats.erase\(reshade::api::format::(\w+)\)", body)
        if excluded:
            yield main.field(start+excluded.start(), "format-policy", "algorithm", 88, "excluded-upgrade-format",
                             detail={"format": excluded[1], "scope": "Preserve both sRGB and non-sRGB views."})
        lut = re.search(r"lut_builder_hash\s*:\s*\{([^{}]+)\}", body)
        table = re.search(r"pixel_shader_hashes_BSI_LUTBuilder\.pixel_shaders = \{([^{}]+)\}", code)
        if (lut and table and _numbers(lut[1]) and _numbers(lut[1]) == _numbers(table[1]) and
                "ChainTextureFormatUpgradesType::DirectDependencies" in body and
                "try_emplace(lut_builder_hash, std::vector<uint8_t>{0}, std::vector<uint8_t>{})" in body):
            yield main.field(start+lut.start(), "lut", "algorithm", 91, "builder-upgrade",
                             detail={"stage": "ps", "hashes": list(_numbers(lut[1])), "rtv": 0,
                                     "dependencies": "direct", "registration_line": main.line(table.start())})


def _iw7(main, start, section):
    formats = re.search(r"texture_upgrade_formats\s*=\s*\{([^{}]+)\}", section)
    if formats and "TextureFormatUpgrades2DSizeFilters::SwapchainResolution" in section and "TextureFormatUpgrades2DSizeFilters::SwapchainAspectRatio" in section:
        yield main.field(start+formats.start(), "format-policy", "algorithm", 88, "texture-upgrade-candidates",
                         detail={"formats": re.findall(r"format::(\w+)", formats[1]),
                                 "filters": ["swapchain-resolution", "swapchain-aspect-ratio"]})
    tone = re.search(r"GameSettings.PCCPeak\s*=\s*(\d+(?:\.\d*)?)f;", section)
    maximum = re.search(r"GameSettings.ExpectedMax\s*=\s*(\d+(?:\.\d*)?)f;", section)
    if tone and maximum:
        yield main.field(start+tone.start(), "post-processing", "algorithm", 85, "color-settings-defaults",
                         detail={"pcc_peak": float(tone[1]), "expected_max": float(maximum[1])})
    pixel = re.search(r"hash_t2xf\s*=\s*0x([\dA-Fa-f]{8})", section)
    blend = re.search(r"if \(cs != 0x([\dA-Fa-f]{8})\)", section)
    if (pixel and blend and all(t in section for t in ("if (!SR::IsOn())", "ps != hash_t2xf",
            "t2xf_state = GameDeviceDataIW7::Waiting", "t2xf_state = GameDeviceDataIW7::WaitOneMore",
            "t2xf_state = GameDeviceDataIW7::Allow"))):
        yield main.field(start+pixel.start(), "pass", "algorithm", 89, "filmic-smaa-sequence",
                         detail={"ps": pixel[1].lower(), "subsequent_cs": blend[1].lower(),
                                 "scope": "SR disabled. Wait one more callback after the blend before allowing the subsequent phase."})


def _family(name, main, algorithm, proof):
    code = main.code
    if name == "BioShock Series":
        for m in re.finditer(r'if\s*\(([^()]+\.exe"[^()]*)\)\s*\{\s*bioshock_game\s*=\s*BioShockGame::(\w+)', code):
            exes = re.findall(r'executable_name\s*==\s*"([^"/\\]+\.exe)"', m[1])
            if exes:
                title = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", m[2].replace("_", " "))
                yield record(title, "bioshock", [main.path], "Executable-specific branch of the shared BioShock module.",
                             {"identity_line": main.line(m.start())}, list(_bioshock(main, m[2])), executables=exes)
    if name != "Call of Duty DX11":
        return
    titles = {"H1": "Call of Duty Modern Warfare Remastered", "H2": "Call of Duty Modern Warfare 2 Campaign Remastered",
              "S1": "Call of Duty Advanced Warfare", "IW7": "Call of Duty Infinite Warfare"}
    for variant in re.finditer(r"struct\s+(H1|H2|S1|IW7)\s+final\s*:\s*COD\b(.*?)(?=struct\s+\w+\s+final\s*:\s*COD\b|\Z)", code, re.S):
        label = variant[1]
        table = re.search(r"std::vector<std::string_view>\s+"+label.lower()+r"\s*=\s*\{([^{}]+)\}", code)
        if not table:
            continue
        exes = re.findall(r'"([^"/\\]+\.exe)"', table[1], re.I)
        if not exes:
            continue
        title = titles[label]
        section = variant[2]
        scope = {"variant": label.lower(), "identity_line": main.line(table.start())}
        found = False
        for key, tag in (("depthcopy", "depth-copy"), ("motionvectors", "motion-vectors"), ("t2x", "smaa-t2x")):
            sign = re.search(r"\bhash_"+key+r"\s*=\s*0x([0-9A-Fa-f]{8})\b", section)
            branch = re.search(r"\bif\s*\([^\n{]*\bps\s*==\s*hash_"+key+r"\s*\)\s*\{", section)
            if not branch or not sign or "ps = original_shader_hashes.pixel_shaders[0]" not in section:
                continue
            base = variant.start(2)+branch.end()
            region = _block(section, branch.end())
            fields = []
            if key == "depthcopy":
                target = re.search(r"OMGetRenderTargets\(1,\s*&(\w+),\s*nullptr\);\s*"
                                   r"SR::Buffers::depth\.rtv\.reset\(\1\)", region)
                if target and "SR::Buffers::depth.rtv->GetResource(" in region:
                    fields.append(main.field(base+target.start(), "depth", "binding", 90, "rtv", method="shader.rtv",
                                             format=0, words=[0], detail={"scope": "Read after the depth-copy draw."}))
            for m in re.finditer(r"PSGetShaderResources\((\d+),\s*1,\s*&(\w+)\);\s*"
                                 r"SR::Buffers::(depth|color_in|motionvectors)\.srv\.reset\(\2\)", region):
                if "SR::Buffers::"+m[3]+".srv->GetResource(" not in region[m.end():m.end()+420]:
                    continue
                field = {"motionvectors": "motion", "color_in": "color", "depth": "depth"}[m[3]]
                if (key == "motionvectors") != (field == "depth"):
                    continue
                fields.append(_view(main, base+m.start(), field, "srv", int(m[1]), algorithm == "crc32",
                                    scope="Fallback if no earlier depth copy." if field == "depth" else
                                    "SMAA T2X input before conversion. Preserve motion linearization."))
            if fields:
                found = True
                signature = Pass(tag, "ps", (sign[1].lower(),), main.path, main.line(variant.start(2)+sign.start()))
                yield record(title, tag, [main.path, *proof], "Variant-specific original shader and saved SR input view.",
                             {**signature.match(algorithm), **scope}, fields, executables=exes)
        if not found:
            fields = list(_iw7(main, variant.start(2), section)) if label == "IW7" else []
            yield record(title, "identity", [main.path], "Executable identifies this branch. No equivalent T2X input capture found.",
                         scope, fields, executables=exes)


def _translated(name, main, raw, algorithm, proof):
    code = main.code
    prefix = "Shaders/"+name+"/"
    shader = {"The Witcher 2": "TW2", "Mass Effect": "ME1", "Medal of Honor Airborne": "MOHA",
              "Borderlands 2 and The Pre-Sequel": "BL2TPS"}[name]
    path = prefix+"Luma_"+shader+"_DepthExtract.hlsl"
    if path not in raw or PurePosixPath(path).stem not in code:
        return
    f = File(path, raw[path])
    if shader == "TW2":
        if not ("Texture2D<float> depth : register(t0)" in f.code and "gd.srv_scene_depth.get_addressof()" in code):
            return
        for key in ("kTonemapBrightPass", "kAOPack"):
            table = re.search(r"DgVoodooHashes\s+"+key+r"\s*=\s*\{([^}]+)\}", code)
            guard = re.search(r"ContainsPixelShader\(original_shader_hashes,\s*"+key+r"\)\)\s*\{", code)
            if not guard or not table or not (numbers := _numbers(table[1])):
                continue
            call = re.search(r"PSGetShaderResources\((\d+),\s*1,\s*game_device_data.srv_scene_depth.put\(\)\)",
                             _block(code, guard.end()))
            if not call:
                continue
            sign = Pass(key, "ps", numbers, main.path, main.line(table.start()))
            pos = guard.end()+call.start()
            field = _view(main, pos, "depth", "srv", int(call[1]), algorithm == "crc32",
                          encoding="Linear view depth.", units="metres", channels="x",
                          scope="Full-resolution depth at the bright pass or AO pack fallback.")
            field["value"] = "srv.x.linear"
            if ("game r32_float depth (linear view-space metres)" in raw[path].lower()
                    and "depth.Load(p)" in f.code):
                field["format"] = 41
                field["detail"]["extraction_line"] = f.line(f.code.index("depth.Load(p)"))
            else:
                field["score"] = min(field["score"], 85)
                field["detail"].pop("units")
            yield record(name, key, [main.path, f.path, *proof], "Depth captured for edge detection in the translated post chain.",
                         sign.match(algorithm), [field])
        return

    if not re.search(r"scene\.Load\(p\)\.([aw])", f.code) or "register(t0)" not in f.code:
        return
    if shader == "BL2TPS":
        if not ("return IsBL2Tonemap(hashes) || IsTPSTonemap(hashes)" in code and
                "gd.srv_scene_depth = scene_srv" in code and "gd.srv_scene_depth.get()" in code):
            return
        # The SMAA edge heuristic negates the alpha. For SR the fill shader
        # decodes the full signed-square representation, including distant Z.
        path = prefix+"Luma_BL2TPS_MotionVectorFill.hlsl"
        if path not in raw or PurePosixPath(path).stem not in code:
            return
        f = File(path, raw[path])
        if not all(token in f.code for token in ("sqrt(abs(encoded)) * (encoded > 0.0 ? 8192.0 : 32.0)",
                   "DecodeFloatW(scene.Load(int3(id.xy, 0)).a)", "depth_from_view.x + depth_from_view.y /")):
            return
        variants = [("Borderlands 2", "kTonemapHash"), ("Borderlands The Pre-Sequel", "kTonemapHashTPS")]
        capture = re.search(r"PSGetShaderResources\((\d+),\s*1,\s*scene_srv.put\(\)\)", code)
    else:
        if "pred_srv = gd.srv_scene.get()" not in code or "CSSetShaderResources(0, 1, &pred_srv)" not in code:
            return
        variants = [(name, "kUberPostHash")]
        if shader == "MOHA":
            variants.append((name, "kGammaCorrectionHash"))
        capture = re.search(r"PSGetShaderResources\((\d+),\s*1,\s*gd.srv_scene.put\(\)\)", code)
    if not capture:
        return
    for title, key in variants:
        if key not in code or key+"_v281" not in code:
            continue
        signatures = [re.search(r"\b"+key+suffix+r"\s*=\s*0x([0-9a-fA-F]{8})", code) for suffix in ("", "_v281")]
        if not all(signatures):
            continue
        if shader != "BL2TPS" and "ContainsPixelShader(hashes, "+key+", "+key+"_v281)" not in code:
            continue
        if shader == "BL2TPS" and not all("hashes.Contains("+key+suffix+"," in code for suffix in ("", "_v281")):
            continue
        sign = Pass(key, "ps", tuple(m[1].lower() for m in signatures), main.path, main.line(signatures[0].start()))
        fields = [_view(main, capture.start(), "color", "srv", int(capture[1]), algorithm == "crc32",
                        channels="rgb", scope="Post-processing input before compositing the HUD.")]
        depth = _view(main, capture.start(), "depth", "srv", int(capture[1]), algorithm == "crc32",
                      channels="w", encoding="Linear view depth in scene alpha.",
                      extraction_line=f.line(f.code.index("scene.Load(")), conversion="Use the current projection to recover device Z.")
        depth["value"] = "srv.w.linear"
        if shader == "BL2TPS":
            depth["value"] = "srv.w.signed-square"
            depth["detail"].update(encoding="Square root of absolute alpha. Scale positive values by 8192 and others by 32.",
                                   minimum_denominator=0.0001, conversion="Clamp projection coefficient A plus B divided by view depth.")
        fields.append(depth)
        row = record(title, key, [main.path, f.path, *proof], "The saved scene view also carries packed depth in its fourth channel.",
                     sign.match(algorithm), fields)
        row["route"] = "dgvoodoo"
        row["match"]["scope_api"] = "DX11 views after dgVoodoo translation."
        yield row


def _block(code, start):
    """Contents following an opening brace, ignoring delimiters in literals."""
    level = 1
    for token in SCOPE.finditer(code, start):
        if token[0] == "{":
            level += 1
        elif token[0] == "}":
            level -= 1
            if not level:
                return code[start:token.start()]
    return ""


def _camera(name, files):
    main = files["main.cpp"]
    if name == "Need for Speed 2016" and "camera.h" in files and "super_resolution_pass.h" in files:
        f = files["camera.h"]
        sr = files["super_resolution_pass.h"]
        if ("camera.GetJitter(render_size)" in sr.code and "-projection[0][2] * 0.5f * float(render_size.width)" in f.code
                and "projection[1][2] * 0.5f * float(render_size.height)" in f.code):
            yield f.field(f.code.index("-projection[0][2]"), "jitter", "algorithm", 92, "projection-jitter",
                          detail={"projection_indices": [[0, 2], [1, 2]], "render_extent_multipliers": [-0.5, 0.5],
                                  "dispatch_line": sr.line(sr.code.index("camera.GetJitter(render_size)"))})
        if ("camera.GetNearPlane()" in sr.code and "camera.GetVerticalFov()" in sr.code and
                "return projection[2][3]" in f.code and "atanf(1.f / projection[1][1])" in f.code):
            yield f.field(f.code.index("return projection[2][3]"), "camera", "algorithm", 92, "reverse-z-projection",
                          detail={"near_plane": [2, 3], "vertical_fov": "Twice the arctangent of the reciprocal of projection row 1, column 1."})
    if name == "Deus Ex Mankind Divided" and "mProjection.m20" in main.code and "desc.ByteWidth == 544" in main.code:
        pos = main.code.index("desc.ByteWidth == 544")
        if re.search(r"struct\s+alignas\(16\)\s+cbSharedPerViewData\s*\{\s*float4x4\s+mProjection;", main.code):
            yield main.field(pos, "camera", "algorithm", 86, "per-view-projection",
                             detail={"cb_bytes": 544, "projection_offset": 0, "scope": "Track the mapped buffer by handle. No fixed slot established."})
    if name == "Middle-earth Shadow of War" and "desc.ByteWidth == 544" in main.code:
        probe = re.search(r"g_jitter_x\s*=\s*\(\(float4\*\)data\)\[(\d+)\].x;\s*"
                          r"g_jitter_y\s*=\s*\(\(float4\*\)data\)\[\1\].y;", main.code)
        if probe and "g_jitter_x * -0.5f" in main.code and "g_jitter_y * 0.5f" in main.code:
            yield main.field(probe.start(), "jitter", "algorithm", 86, "mapped-float2",
                             detail={"cb_bytes": 544, "byte_offset": int(probe[1])*16, "multipliers": [-0.5, 0.5],
                                     "scope": "Applied directly to mapped values. No fixed slot established."})
    if name == "Borderlands 2 and The Pre-Sequel" and {"motion_vector_patch.h", "MotionVectorPatches.h"} <= files.keys():
        f = files["motion_vector_patch.h"]
        layout = files["MotionVectorPatches.h"]
        slot = re.search(r"\bOBJECT_SLOT\s*=\s*(\d+);", f.code)
        row = re.search(r"\bOBJECT_ROW_OFFSET\s*=\s*(\d+);", f.code)
        if (slot and row and "VIEW_PROJECTION_ROW = OBJECT_ROW_OFFSET" in layout.code and
                "kViewProjectionOffset = MotionVectorPatches::VIEW_PROJECTION_ROW * 16" in main.code and
                "MotionVectorPatches::OBJECT_SLOT" in main.code and "m[column * 4 + row]" in main.code):
            yield f.field(slot.start(), "camera", "algorithm", 92, "vp",
                          detail={"stage": "vs", "cb": int(slot[1]), "byte_offset": 16*int(row[1]),
                                  "row_line": f.line(row.start()), "layout": "column-major",
                                  "scope": "Translated object draws with a confirmed current-frame camera. Exclude unrelated draw constants."})
            yield layout.field(layout.code.index("VIEW_PROJECTION_ROW = OBJECT_ROW_OFFSET"), "camera", "algorithm", 86,
                               "view-projection-row", detail={"source": "Object constants after dgVoodoo translation."})
    if "GetViewProjectionCamera(" in main.code and "camera.depth_a =" in main.code and "camera.depth_b =" in main.code:
        if "dot_23 / dot_33" in main.code and "at(2, 3) - camera.depth_a * at(3, 3)" in main.code:
            yield main.field(main.code.index("camera.depth_a ="), "depth", "algorithm", 90, "projection-depth-coefficients",
                             detail={"coefficient_a": "Project row 2 onto row 3 using XYZ only.",
                                     "coefficient_b": "Subtract A times row 3 W from row 2 W.",
                                     "scope": "Use the current frame view-projection matrix, with a nondegenerate perspective row."})


def _rendering(f):
    """Author settings are evidence about the mod, never measured native signal values."""
    for m in re.finditer(r"\b(swapchain_upgrade_type|swapchain_format_upgrade_type|texture_format_upgrades_type)"
                         r"\s*=\s*(?:SwapchainUpgradeType|TextureFormatUpgradesType)::(\w+);", f.code):
        target = m[1].removesuffix("_type").replace("_", "-")
        yield f.field(m.start(), "format-policy", "algorithm", 87, target, detail={"mode": m[2]})
    for m in re.finditer(r"\btexture_upgrade_formats\s*=\s*\{([^{}]+)\}", f.code):
        formats = list(dict.fromkeys(re.findall(r"format::(\w+)", m[1])))
        if formats:
            yield f.field(m.start(), "format-policy", "algorithm", 86, "texture-upgrade-candidates",
                          detail={"formats": formats, "scope": "Initial candidate set. Subject to later exclusions and live resource tests."})
    for m in re.finditer(r"GetShaderDefineData\((POST_PROCESS_SPACE_TYPE|GAMMA_CORRECTION_TYPE|VANILLA_ENCODING_TYPE|"
                         r"EARLY_DISPLAY_ENCODING)_HASH\)\.SetDefaultValue\('(\d)'\)", f.code):
        yield f.field(m.start(), "transfer", "algorithm", 85, slug(m[1]), detail={"default_mode": int(m[2])})
    for m in re.finditer(r"(?m)^\s*(?:\w+[.])?(?:draw_data|draw|sr_dd|settings_data|settings|dd)?[.]"
                         r"(hdr|auto_exposure|dynamic_resolution|exposure|bias_mask|transparency_mask|reactive_mask|"
                         r"near_plane|far_plane|vertical_fov|camera_near|camera_far|camera_fov|frame_index)\s*=\s*([^;,\n]+)[;,]", f.code):
        value = m[2].strip()
        if value in {"NULL", "nullptr", "0"}:
            continue
        if m[1] in {"hdr", "auto_exposure", "dynamic_resolution"}:
            detail = {"enabled": value == "true"} if value in {"true", "false"} else {"selection": "runtime"}
        else:
            detail = {"source": "prepared dispatch input"}
        yield f.field(m.start(1), "dispatch", "algorithm", 82, slug(m[1]), detail=detail)


def _markers(name, main, algorithm, proof, views, shaders):
    """Capture positive pass recognizers even where the handler never acquires a view."""
    for key in shaders.table.values():
        if key in views and views[key]:
            continue
        tag = _pass(key.label)
        if not re.search("taa|smaa|tonemap|velocity|temporal|exposure|resolve|motion|depth|hud|ui|postprocess|"
                         "upscal|sharpen|fxaa|gbuffer|swapchain|present|composite|bloom|^aa$", tag):
            continue
        candidates = re.finditer(r"\b(?:original_shader_hashes|hashes)\.Contains\("+re.escape(key.label)+r"\)", main.code)
        tests = []
        for m in candidates:
            line = main.code[main.code.rfind("\n", 0, m.start())+1:m.start()]
            if re.match(r"\s*&&\s*false\b", main.code[m.end():]) or "ASSERT" in line:
                continue
            tests.append((line.rstrip().endswith("!"), m.start()))
        if not tests:
            continue
        negative, pos = min(tests)
        field = main.field(pos, "pass", "hint", 78, "exclusion-test" if negative else "pass-recognizer",
                           detail={"scope": "A signature test alone does not identify the consumed views or the active permutation."})
        yield record(name, "marker-"+slug(key.label)+"-"+key.hashes[0], [main.path, key.path, *proof],
                     "The module tests this shader family during rendering. Verify branch conditions before using the marker.",
                     key.match(algorithm), [field])


def _mafiade_resolve(rows, main, files, raw):
    """Bind the documented resolve pair to its original views, before any SR conversions."""
    notes = raw[main.path]
    layout = re.search(r"TAA resolve\s+0x([0-9A-Fa-f]{8}) / 0x([0-9A-Fa-f]{8})[^\n]*\n"
                       r"//\s+3 textures: t0 = jittered HDR colour [^,\n]+, t1 = TAA history,\s*"
                       r"//\s+t2 = UV space motion vectors \(R16G16B16A16_FLOAT\)", notes)
    if not layout:
        return
    # The list can acquire additional variants. Never inherit the annotated pair's
    # interpretation for another shader, a pre-TAA copy or a different slot layout.
    pair = [{"algorithm": "crc32", "hash": h.lower()} for h in layout.groups()]
    row = next((r for r in rows if r["match"].get("shaders") == pair and
                r["match"].get("stage") == "ps" and r["match"].get("pass") == "taa"), None)
    if not row:
        return
    views = {f["field"]: f for f in row["fields"]}
    if any((views.get(role, {}).get("value"), views.get(role, {}).get("words")) != expected for role, expected in
           (("color", ("srv", [0])), ("motion", ("srv", [2])), ("pass", ("rtv", [0])))):
        return
    code = main.code
    start = code.find("PSGetShaderResources(0, ARRAYSIZE(srvs), &srvs[0])",
                      code.find("!original_shader_hashes.Contains(shader_hashes_AA)"))
    end = code.find("sr_implementation->Draw(sr_instance_data, native_device_context, draw_data)", start)
    if start < 0 or end < 0:
        return
    resolve = code[start:end]
    if not all(s in resolve for s in (
            "MafiaDE::ReadResolveInput(srvs[slot].get(), render_width, render_height, false, source_color)",
            "MafiaDE::ReadResolveInput(srvs[mv_slot].get(), render_width, render_height, true, motion_vectors)",
            "!source_is_valid || !motion_is_valid || source_color == motion_vectors")):
        return
    history_line = notes.count("\n", 0, layout.start()) + 2
    row["fields"].append(_view(main, start, "history", "srv", 1, True, layout_line=history_line))

    # Only the active pixel-stage copy feeds the current phase. The diagnostics
    # also query b0 and the development branch can flip or delay the phase.
    phase = re.search(r"game_device_data\.jitter_px = float2\(f\[(\d+)\], f\[(\d+)\]\);", resolve)
    cb = re.search(r"PSGetConstantBuffers\((\d+), 1, cbs\);", resolve)
    if (phase and cb and cb.end() < phase.start() and int(phase[2]) == int(phase[1]) + 1
            and f"PS constant buffer slot {cb[1]}, floats {phase[1]}/{phase[2]}, already in pixel space" in notes
            and all(s in resolve[cb.end():phase.start()] for s in (
                "CopyResource(game_device_data.cb_staging.get(), cbs[0])",
                "Map(game_device_data.cb_staging.get(), 0, D3D11_MAP_READ, 0, &m)",
                "const float* f = static_cast<const float*>(m.pData);"))
            and all(s in resolve[phase.end():] for s in (
                "const float2 jitter_value = game_device_data.jitter_px;", "const float jitter_sign = 1.f;",
                "draw_data.jitter_x = jitter_value.x * jitter_sign;", "draw_data.jitter_y = jitter_value.y * jitter_sign;"))):
        row["fields"].append(main.field(start + phase.start(), "jitter", "binding", 96, "pixels++",
                                        method="shader.cbv", words=[int(cb[1]), 4 * int(phase[1])], format=0,
                                        detail={"slot_line": main.line(start + cb.start())}))

    # A zero delta is a stationary sample for these two resolves. The UV scale
    # alone cannot distinguish a full-frame field from sparse object motion.
    helper = files.get("taa_inputs.h")
    common = "Source/Core/includes/super_resolution.h"
    if not helper or common not in raw:
        return
    settings = File(common, raw[common])
    fp16 = "const bool fp16 = view_desc.Format == DXGI_FORMAT_R16G16B16A16_FLOAT && desc.Format == DXGI_FORMAT_R16G16B16A16_FLOAT;"
    default = "bool mvs_jittered = false;"
    scales = [f"settings_data.mvs_{a}_scale = (game_device_data.sr_mv_scale_by_resolution ? "
              f"device_data.render_resolution.{a} : 1.f) * mv_sign;" for a in "xy"]
    sign = "const float mv_sign = game_device_data.mv_scale_sign > 0 ? 1.f : -1.f;"
    submit = "draw_data.motion_vectors = motion_vectors.get();"
    evidence = {"equation_line": "prevUV = curUV + t2.xy", "static_line": "near-zero static motion",
                "coverage_line": "DLSS writes the whole frame"}
    if ("bool ReadResolveInput(" not in helper.code or fp16 not in helper.code
            or "if (!(motion_vectors ? fp16 : (r11 || fp16))) return false;" not in helper.code
            or "desc.Width != width || desc.Height != height" not in helper.code
            or default not in settings.code or "settings_data.mvs_jittered" in resolve
            or "int mv_scale_sign = 1;" not in code or "int sr_mv_scale_by_resolution = 1;" not in code
            or not all(s in resolve for s in (*scales, sign, submit, "SR::SettingsData settings_data;"))
            or not all(s in notes for s in evidence.values())):
        return
    row["paths"] = sorted(set(row["paths"]) | {helper.path, common})
    motion = views["motion"]
    motion.update(format=10, value="srv.xy.uv++.dense.unjittered")
    motion["detail"].update(check_view=helper.path, format_line=helper.line(helper.code.index(fp16)),
                            settings=common, default_line=settings.line(settings.code.index(default)),
                            unit_lines=[main.line(start + resolve.index(s)) for s in scales],
                            submit_line=main.line(start + resolve.index(submit)),
                            convention="current-to-previous", channels="xy", units="uv",
                            zero_is_stationary=True, mvs_jittered=False,
                            **{k: notes.count("\n", 0, notes.index(s)) + 1 for k, s in evidence.items()})


def _twau_depth(rows, main, raw):
    # The replacement preserves both components. Its temporary SRV formats
    # describe the copies, not a channel or unit for the original TAA input.
    for row in rows:
        for item in list(row["fields"]):
            if item["field"] != "depth" or item["value"] not in {"rtv.linear", "srv.linear"}:
                continue
            info = item["detail"]
            info["depth_evidence_version"] = 1
            if item["value"] == "srv.linear":
                submit = re.search(r"draw_data\.depth_buffer\s*=\s*depth_resource\.get\(\);", main.code)
                if (submit and "srv_depth->GetResource(depth_resource.put())" in main.code[:submit.start()]
                        and "settings_data.inverted_depth = false;" in main.code[:submit.start()]):
                    info.update(sr_submission_line=main.line(submit.start()), sr_inverted_depth=False,
                                scope="SR receives this resource directly. Its SR settings do not determine the native depth scale or channel.")
                continue
            path = "Shaders/The Wolf Among Us Remastered/Luma_TWAU_DepthUpscale.hlsl"
            if path not in raw:
                continue
            shader = File(path, raw[path])
            copies = re.search(r"EnsureSRVCopy\(native_device,\s*linear_texture\.get\(\),\s*DXGI_FORMAT_R32G32_FLOAT,"
                               r"[^;{}]*EnsureSRVCopy\(native_device,\s*depth_texture\.get\(\),\s*DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS,",
                               main.code)
            paired = re.search(r"outLinearDepth\s*=\s*LinearDepth\.Load\(int3\(src,\s*0\)\);\s*"
                               r"outDepth\s*=\s*Depth\.Load\(int3\(src,\s*0\)\);", shader.code)
            views = re.search(r"srvs\[2\]\s*=\s*\{game_device_data\.depth_upscale_linear_srv\.get\(\),\s*"
                              r"game_device_data\.depth_upscale_depth_srv\.get\(\)\}", main.code)
            if not (copies and paired and views
                    and "linear_resource = game_device_data.scene_linear_depth_resource.get()" in main.code
                    and "PSSetShaderResources(0, 2, srvs)" in main.code
                    and "Texture2D<float2> LinearDepth : register(t0)" in shader.code
                    and "Texture2D<float> Depth : register(t1)" in shader.code
                    and "out float2 outLinearDepth : SV_Target0" in shader.code
                    and "out float outDepth : SV_Depth" in shader.code):
                raise ValueError("Review the paired depth views in "+path)
            info.update(copy_line=main.line(copies.start()), copy_format=16, copy_channels="xy",
                        scope="Both components survive the upscale. Use the accompanying scene DSV for device depth.")
            copy = {"linear_copy_srv": 0, "depth_copy_srv": 1, "depth_copy_format": 21, "same_source_texel": True,
                    "outputs": ["float2-rtv0", "sv-depth"]}
            if ("int2 renderSize = int2(round(OutputSize * RenderScale))" in shader.code
                    and "int2 src = min(int2(pos.xy * RenderScale), renderSize - 1)" in shader.code):
                copy.update(source_origin=[0, 0], source_texel="min(floor(pixel_center * render_scale), render_size - 1)",
                            render_size="round(output_size * render_scale)")
            row["paths"] = sorted(set(row["paths"]) | {path})
            row["fields"].append(shader.field(paired.start(), "depth", "algorithm", 90, "paired-depth-upscale",
                                              detail=copy))


def _dishonored(rows, raw):
    """Separate shared shaders from the standalone Death of the Outsider variants."""
    if "Death of the Outsider" not in raw:
        yield from rows
        return
    games = {"DH2": "Dishonored 2", "DH DOTO": "Dishonored Death of the Outsider"}
    ownership = {}
    for i, line in enumerate(raw.splitlines(), 1):
        code, _, comment = line.partition("//")
        if "shaders.emplace" in code:
            owners = [title for token, title in games.items() if token in comment]
            for h in _numbers(code):
                ownership[h] = (i, owners)
    for row in rows:
        match = row["match"]
        if "signature_line" not in match:
            yield row
            continue
        signatures = match.get("shaders") or [match["shader"]]
        for game in games.values():
            selected = [sig for sig in signatures if game in (ownership.get(sig["hash"], (0, []))[1] or ["Dishonored 2"])]
            if not selected:
                continue
            scoped = {k: v for k, v in match.items() if k not in ("shader", "shaders")}
            if len(selected) == 1:
                scoped["shader"] = selected[0]
            else:
                scoped["shaders"] = selected
            if selected[0]["hash"] in ownership:
                scoped["signature_line"] = ownership[selected[0]["hash"]][0]
            if game == "Dishonored 2":
                key = row["id"]
            else:
                key = _id(game, match["stage"], match["pass"], selected[0]["hash"])
            yield dict(row, name=game, game_id=game_id(game), id=key, match=scoped)


def _owned(path, text):
    if EXTERNAL.search(path):
        return False
    header = text[:2200]
    return not re.search(r"Unreal Engine EULA|Modified from Unreal Engine source|"
                         r"SPDX-License-Identifier:\s*(?!LicenseRef-Luma)\S+|"
                         r"(?:Copyright\s+(?:\(c\)\s*)?\d{4}(?![^\n]*Filippo Tarpini))|"
                         r"BSD 2-Clause|Public Domain license|under the MIT license", header, re.I)


def extract(src):
    license_text = src.text("LICENSE.md")
    notice = Path(__file__).resolve().parents[1] / "sources/luma-license.md"
    if license_text.replace("\r\n", "\n").strip() != notice.read_text("utf-8").strip():
        raise ValueError("Review changed Luma redistribution terms before extraction")
    game_dirs = sorted(p.split("/")[2] for p in src.files if re.fullmatch("Source/Games/[^/]+/main.cpp", p))
    raw = {}
    for path in src.files:
        if path == "Shaders/Unreal Engine/Unreal Engine EULA.md":
            if "Luma_Tonemap_UE3.hlsl" in src.text(path):
                raise ValueError("Review changed UE3 shader license before extraction")
        if path.startswith(GAMES) and path.endswith("/THIRD_PARTY_NOTICES.txt"):
            notice = src.text(path)
            if (path != GAMES+"Quantum Break/THIRD_PARTY_NOTICES.txt" or
                    "RenoDX (LUT scaling and film grain)" not in notice or "MIT License" not in notice):
                raise ValueError("Review third-party scope: "+path)
        if (not path.startswith((GAMES, "Source/Core/", "Shaders/")) or EXTERNAL.search(path) or
                not path.lower().endswith((".cpp", ".h", ".hpp", ".hlsl", ".hlsli", ".inl", ".hxx", ".inc"))):
            continue
        text = src.text(path)
        if _owned(path, text):
            raw[path] = text
    core = clean(raw.get(CORE, ""))
    crc = clean(raw.get(HASH, ""))
    full_crc = ("strip_original_shaders_debug_data = false" in core and
                re.search(r"Shader::BinToHash\([^;]+orig_desc->code\),\s*orig_desc->code_size\)", core) and
                re.search(r"BinToHash\([^{};]+\)\s*\{\s*return compute_crc32\([^;]+bin\),\s*size\);", crc))
    proof = [p for p in (CORE, HASH) if p in raw]
    rows = list(_shared(raw))
    for name in game_dirs:
        prefix = GAMES+name+"/"
        if prefix+"main.cpp" not in raw:
            raise ValueError("Review module attribution: "+prefix)
        files = {p[len(prefix):]: File(p, text) for p, text in raw.items() if p.startswith(prefix)}
        main = files["main.cpp"]
        stripped = re.search(r"\bstrip_original_shaders_debug_data\s*=\s*true\b", main.code)
        algorithm = ("crc32-stripped" if stripped else "crc32") if full_crc else "luma-unverified"
        module = list(_bindings(name, files, algorithm, proof))
        if name in TRANSLATED:
            module.extend(_translated(name, main, raw, algorithm, proof))
        module.extend(_family(name, main, algorithm, proof))
        if name in ENGINES:
            module.extend(_engine(name, files, raw))
        if name == "Unreal Engine":
            module.extend(_ue_policy(raw, files))
        fields = [field for f in files.values() for field in _algorithms(f)]
        fields.extend(_camera(name, files))
        if name != "_Template":
            fields.extend(_rendering(main))
        for p, text in raw.items():
            if not p.startswith("Shaders/"+name+"/") or not p.lower().endswith((".hlsl", ".hlsli")):
                continue
            f = File(p, text)
            module.extend(_hlsl(name, f, algorithm, proof))
            if "decode" in p.lower():
                fields.extend(_motion(f))
        if stripped:
            fields.append(main.field(stripped.start(), "pass", "blocked", 40, "strip-debug-data",
                                     detail={"reason": "Debug data may be removed before CRC32. Full container hashes can differ."}))
        if fields or not module:
            reason = ("Module rendering policies or SR conversions. Runtime state and active settings determine the result."
                      if fields else "No supported temporal view, shader sampling or dispatch dataflow identified in this module.")
            api = "dx11" if re.search(r"D3D11|(?:PS|CS)GetShaderResources", main.code) else None
            module.append(record(name, "module", [main.path], reason, {"module": slug(name)}, fields, api=api))
        if name == "Mafia Definitive Edition":
            _mafiade_resolve(module, main, files, raw)
        if name == "The Wolf Among Us Remastered":
            _twau_depth(module, main, raw)
        if name == "Dishonored 2":
            module = list(_dishonored(module, raw[main.path]))
        authors = []
        for m in re.finditer(r'(?:is developed by ([\w-]+(?: and [\w-]+)*) and is (?:open source|free)|"Mod by ([\w-]+)")',
                             main.code):
            authors.extend((m[1] or m[2]).split(" and "))
        for row in module:
            if any(field["value"] in ("builder-upgrade", "hdr-sharpen-upgrade") for field in row["fields"]):
                layout = "Source/Core/includes/resource_upgrades.hpp"
                if not re.search(r"struct AutoTextureFormatUpgradeShaderHash\s*\{\s*std::vector<uint8_t> rtv_slots;\s*"
                                 r"std::vector<uint8_t> uav_slots;", clean(raw.get(layout, ""))):
                    raise ValueError("Review changed LUT/HDR upgrade slots in "+layout)
                row["paths"] = sorted(set(row["paths"]) | {layout})
            row["authors"] = list(dict.fromkeys(row["authors"]+authors))
        rows.extend(module)
    return rows
