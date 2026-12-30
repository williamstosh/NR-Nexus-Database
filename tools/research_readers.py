"""Executable projections of the rendering facts. Keep source acquisition out of this module."""
from __future__ import annotations

import re

HASH_WIDTHS = {"crc32": 8, "fnv1a32": 8, "fnv1a64-short": 16, "dxbc-digest64-le": 16}
MOTION = re.compile(r"srv(?:\.(?:xy|yz)(?:\.(?:ndc\+-\.current|ndc\+-|ndc-\+|uv\+\+|uv--|height--|ue[45]))?)?")
CAMERA = {"vp": 2, "vp-prev": 3, "clip-to-prev": 2, "inverse-vp": 2, "clip-world-prev": 5,
          "inverse-vp-origin": 3, "inverse-vp-origin-xyw": 4, "inverse-vp-prev": 3,
          "vp-prev-column-jittered": 5}


def signature_valid(match):
    if match.get("scope") != "shader":
        return False
    if match.get("stage") == "vs" and match.get("ctab"):
        return match["ctab"] == "fViewProj"
    if match.get("stage") not in {"cs", "ps", "vs"}:
        return False
    if terms := match.get("shader_markers"):
        return isinstance(terms, list) and all(isinstance(t, str) and 0 < len(t) <= 256 for t in terms)
    code = match.get("shader", {})
    if not isinstance(code, dict):
        return False
    value = code.get("hash", "")
    return (isinstance(value, str) and len(value) == HASH_WIDTHS.get(code.get("algorithm"))
            and bool(re.fullmatch("[0-9a-f]+", value)) and int(value, 16) != 0)


def supported(api, match, field):
    """Test the named reader's actual units, offsets and input role, one field at a time."""
    if not signature_valid(match):
        return False
    role, method = field["field"], field["method"]
    value, words = field["value"], field["words"]
    if not all(type(x) is int and 0 <= x < 2**32 for x in words):
        return False
    stage = match["stage"]
    if api in {"dx9", "dx9ex"}:
        if method == "shader.ctab":
            return stage == "vs" and role == "camera" and not words and value == match.get("ctab")
        return (stage == "ps" and method == "shader.srv" and role in {"color", "depth", "motion"}
                and value == "srv" and len(words) == 1 and words[0] < 16)
    if api == "opengl":
        if method == "shader.sampler":
            return (stage == "ps" and role in {"color", "depth", "motion"} and not words
                    and bool(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", value)))
        return method == "shader.constants" and role == "camera" and value == "vp" and words == [4, 128]
    if api == "dx12" and stage == "vs":
        return (method == "shader.cbv" and words and words[0] < 64 and all(w % 4 == 0 and w < 65536 for w in words[1:])
                and ((role == "camera" and value == "vp-prev" and len(words) == 5)
                     or (role == "jitter" and value == "ndc+-" and len(words) == 3)
                     or (role == "dimensions" and value in {"float2", "render-fraction"} and len(words) == 2)))
    if api not in {"dx11", "dx12"} or stage not in {"cs", "ps"}:
        return False
    if method == "shader.srv.space":
        # A separate method keeps older, independently updated clients from
        # resolving the register in space zero. The reader maps the reflected
        # descriptor range, not the bounded arrays used for generic discovery.
        return (api == "dx12" and role == "depth" and value == "srv"
                and len(words) == 2 and words[0] != 0xffffffff and words[1] != 0)
    if method == "shader.srv":
        if len(words) != 1 or words[0] >= 128:
            return False
        if role == "motion":
            return value == "srv.xy.uv++.dense.unjittered" or bool(MOTION.fullmatch(value))
        if role == "depth":
            return value in {"srv", "srv.x"} or api == "dx11" and (
                value in {"srv.w.linear", "srv.w.signed-square"}
                or value == "srv.x.linear" and field["format"] in {0, 41, 54})
        if role == "ui":
            return value in {"srv", "srv.transmittance"}
        if role == "hudless":
            return value in {"srv", "srv.display"}
        return role in {"color", "history"} and value == "srv"
    if method == "shader.output":
        return (role == "pass" and len(words) == 1 and words[0] < (8 if stage == "ps" else 64)
                and value == ("rtv" if stage == "ps" else "uav"))
    if method == "shader.rtv":
        return api == "dx11" and stage == "ps" and (
            (role == "hudless" and value == "rtv-before" and words == [0])
            or (role in {"motion", "depth"} and value == "rtv" and len(words) == 1 and words[0] < 8))
    if method == "shader.dsv":
        return api == "dx11" and stage == "ps" and role == "depth" and value == "dsv" and words == [0]
    if method == "shader.uav":
        return (value == "uav" and len(words) == 1 and words[0] < 64 and stage == "cs"
                and (role in {"motion", "depth", "history"} or api == "dx12" and role == "color"))
    if method != "shader.cbv" and not (api == "dx12" and method == "shader.root-cbv"):
        return False
    if api == "dx11" and role == "camera" and value == "view-ray-prev-xyw":
        # Two constant buffers, with byte offsets relative to each binding.
        return len(words) == 5 and words[0] < 14 and words[3] < 14 and all(
            w % 4 == 0 and w < 65536 for w in (words[1], words[2], words[4]))
    if len(words) < 2 or words[0] >= (14 if api == "dx11" else 64) or any(w % 4 or w >= 65536 for w in words[1:]):
        return False
    if role == "jitter":
        if api == "dx11" and value == "inverse-vp+-":
            return len(words) == 3
        return (len(words) in ((2, 3, 5) if api == "dx11" else (2,))
                and bool(re.fullmatch(r"(?:ndc|uv|pixels|half-pixels)[+-]{2}", value))
                and (api == "dx11" or not value.startswith("half-")))
    if role == "camera":
        return (CAMERA.get(value) == len(words)
                and (api == "dx11" or value in {"vp-prev", "vp", "clip-to-prev"}))
    if role == "dimensions":
        return value in {"float2", "uint2"} and len(words) in (2, 3)
    if role == "reset":
        return value in {"flag", "counter", "zero-flag"} and len(words) == 2
    return api == "dx12" and role == "sr" and value == "fsr2" and len(words) == 2


def previous_camera_recipe(cameras, item):
    """Link a previous projection to its reader. The fragment cannot raise the reader's score."""
    # Only a previous VP is a fragment. A three-word vp-prev is already a pair.
    previous = [f for f in cameras if f["value"] in ("vp-prev", "vp-prev-xyw") and len(f.get("words", [])) == 2]
    if len(previous) != 1:
        return None
    prev = previous[0]
    slot, offset = prev["words"]
    before = prev.get("detail", {})
    pairs = []
    for current in cameras:
        words, value = current.get("words", []), current["value"]
        if not words or words[0] != slot:
            continue
        detail = current.get("detail", {})
        if value == "view-ray-prev-xyw" and len(words) == 5 and words[2] == offset:
            if (prev["value"] == "vp-prev" and detail.get("order") == before.get("order") == "row-major"
                    and detail.get("rows") == before.get("rows") == "xyw"):
                pairs.append((current, value, words))
        elif value == "inverse-vp-origin" and len(words) == 3:
            if (prev["value"] == "vp-prev-xyw" and detail.get("order") == before.get("order") == "row-major"
                    and detail.get("space") == "camera-relative" and before.get("rows") == "xyw"):
                pairs.append((current, "inverse-vp-origin-xyw", [*words, offset]))
        elif value == "inverse-vp" and len(words) == 2:
            # The patched shader constants contain the same product and identity.
            if (prev["value"] == "vp-prev" and detail.get("storage") == before.get("storage") == "column-major"
                    and detail.get("when_patched") == "precomposed" and before.get("when_patched") == "identity"):
                pairs.append((current, "inverse-vp-prev", [*words, offset]))
    if len(pairs) == 1 and item is pairs[0][0]:
        return prev, *pairs[0][1:]
    return None


def motion_recipe(fields, value):
    """Join an explicit source binding to its own decode recipe, never infer a curve from a game name."""
    if value != "srv":
        return value, None
    for index, field in enumerate(fields):
        if field["field"] != "motion" or field["kind"] != "algorithm":
            continue
        d = field.get("detail", {})
        if d.get("units") == "render-height" and d.get("pixel_signs") == [-1, -1]:
            return "srv.xy.height--", index
        if d.get("bias", d.get("bias_fraction")) not in ("32767/65535", [32767, 65535]):
            continue
        if d.get("divisor") != 0.2495 or d.get("scale", d.get("ndc_to_uv", d.get("extent_scale"))) != [-0.5, 0.5]:
            continue
        if d.get("channels") != "xy" and d.get("object_when") != "encoded-x-positive":
            continue
        curve = d.get("post_decode")
        if field["value"] == "ue4-object-or-translated-camera":
            curve = "linear"
        if curve in ("linear", "signed-square-half"):
            return ("srv.xy.ue4" if curve == "linear" else "srv.xy.ue5"), index
    return value, None
