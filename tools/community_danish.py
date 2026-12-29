"""Read GreatDanish1026 game integrations and the RenoDX fork as source data.

Keep original game bindings separate from replacement shaders, texture storage
formats, and derived image recipes. A D3D12 root parameter is not a b register.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from upstream_extractors import temporal

VERSION = 1
# Only the affected jobs pick up a new digest. The other games share VERSION.
DEPTH_EVIDENCE_VERSION = 1
SPACE_EVIDENCE_VERSION = 1
FINDINGS = 'docs/FINDINGS.md'
HOST = 'src/upscaler.cpp'
COMMON = 'src/common.hpp'
MAIN = 'src/main.cpp'
MOTION = 'src/motion.hlsl'
PROBE = 'src/probe.cpp'
PREPARE = 'src/shaders/dlss_prepare.hlsl'
UE = 'Unreal Engine'
GAMES = {
    'Stray': ('stray', 'Stray'),
    'Visage': ('visage', 'Visage'),
    'Reunion': ('life-is-strange-reunion', 'Life is Strange: Reunion'),
    'DoubleExposure': ('life-is-strange-double-exposure', 'Life is Strange: Double Exposure'),
    'TrueColors': ('life-is-strange-true-colors', 'Life is Strange: True Colors'),
    'Nobody': ('nobody-wants-to-die', 'Nobody Wants to Die'),
    'Callisto': ('the-callisto-protocol', 'The Callisto Protocol'),
    'DeadIsland2': ('dead-island-2', 'Dead Island 2'),
    'StageTour': ('stage-tour', 'Stage Tour'),
    'DyingLight': ('dying-light', 'Dying Light'),
    'Digimon': ('digimon-story-time-stranger', 'Digimon Story: Time Stranger'),
    'The-Quarry---': ('the-quarry', 'The Quarry'),
    'BtS': ('life-is-strange-before-the-storm-remastered', 'Life is Strange: Before the Storm Remastered'),
    'Remnant': ('remnant-2', 'Remnant II'),
    'Routine': ('routine', 'Routine'),
    'Resonance': ('resonance-a-plague-tale-legacy', 'Resonance: A Plague Tale Legacy'),
    'FallenOrder': ('star-wars-jedi-fallen-order', 'Star Wars Jedi: Fallen Order'),
    'LiS2': ('life-is-strange-2', 'Life is Strange 2'),
    'StillWakesThe': ('still-wakes-the-deep', 'Still Wakes the Deep'),
    'AITD': ('alone-in-the-dark-2024', 'Alone in the Dark (2024)'),
    'AW': ('alan-wake-remastered', 'Alan Wake Remastered'),
    'LostRecords': ('lost-records', 'Lost Records: Bloom & Rage'),
    'TSC2NoReload': ('the-sinking-city-2', 'The Sinking City 2'),
    'FrankStone': ('the-casting-of-frank-stone', 'The Casting of Frank Stone'),
    'RE6': ('resident-evil-6', 'Resident Evil 6'),
    'LiSRemastered': ('life-is-strange-remastered', 'Life is Strange Remastered'),
    'UntilDawn': ('until-dawn-2024', 'Until Dawn (2024)'),
}


def slug(title):
    return re.sub('[^a-z0-9]+', '-', title.lower().replace("'", "")).strip('-')


def identity(value, algorithm='fnv1a32'):
    return {'algorithm': algorithm, 'hash': value.lower()}


def shader(stage, effect, key, **details):
    entry = {'stage': stage, 'pass': effect, **details}
    entry['shaders' if isinstance(key, list) else 'shader'] = key
    return entry


class Reader:
    def __init__(self, source):
        self.src = source
        self.repo = source.project.split('/')[-1]
        self.family = self.repo.removesuffix('DLSS').removesuffix('Tweaks')
        self.game = GAMES.get(self.family, (None, self.repo))
        self.files = {}
        self.authors = []
        if 'LICENSE' in source.files:
            license_text = self.read('LICENSE')
            if 'MIT License' in license_text and 'Permission is hereby granted' in license_text:
                self.license = 'MIT'
            elif 'GNU GENERAL PUBLIC LICENSE' in license_text and 'Version 3,' in license_text:
                self.license = 'GPL-3.0-or-later' if 'GPL-3.0-or-later' in self.read('README.md') else 'GPL-3.0-only'
            else:
                raise ValueError(f'{source.project}: review root license')
            author = re.search(r'(?im)^Copyright \(c\) \d{4} (.+)', license_text)
            if author:
                self.authors.append(author[1].strip())
        else:
            self.license = 'NOASSERTION'

    def read(self, path):
        if path not in self.files:
            self.files[path] = self.src.text(path)
        return self.files[path]

    def find(self, path, pattern):
        result = re.search(pattern, self.read(path), re.MULTILINE)
        if not result:
            raise ValueError(f'{self.src.project}/{path}: review changed evidence {pattern[:80]}')
        return result

    def line(self, path, match):
        if isinstance(match, str):
            match = self.find(path, match)
        return self.read(path).count('\n', 0, match.start()) + 1

    def key(self, name, path=COMMON):
        hit = self.find(path, rf'^\s*constexpr uint32_t {name}\s*=\s*0x([\da-fA-F]{{8}})[uU]?;')
        if hit[1].lower().startswith(('dead000', 'fffffff')) or not int(hit[1], 16):
            raise ValueError(f'{self.repo}: inactive shader {name}')
        return identity(hit[1])

    def field(self, role, path, match, value, kind='algorithm', score=86, **extra):
        return dict(field=role, kind=kind, score=score, path=path, line=self.line(path, match), value=value, **extra)

    def slot(self, role, path, match, slot, view=0, kind='srv', score=96, value=None, **detail):
        method = 'shader.output' if role == 'pass' else 'shader.' + kind
        extra = dict(method=method, words=[int(slot)], format=view)
        if detail:
            extra['detail'] = detail
        return self.field(role, path, match, value or kind, 'binding', score, **extra)

    def cb(self, role, path, match, value, words, **detail):
        return self.field(role, path, match, value, 'binding', 96, method='shader.cbv', words=words,
                          **({'detail': detail} if detail else {}))

    def entry(self, tag, api, reason, match, fields, *paths, engine=UE, game=None, **extra):
        game_id, title = game or self.game
        if game_id and game is None and 'README.md' in self.src.files:
            paths = (*paths, 'README.md')
            readme = self.read('README.md')
            # The installation target, not the launcher, compiler or crash helper.
            candidates = set(re.findall(r'\x60([^/\x60\\\r\n]{1,70}\.exe)\x60', readme))
            targets = sorted(name for name in candidates if name.lower() not in ('dxc.exe', 'fxc.exe'))
            if len(targets) == 1:
                extra.setdefault('executables', targets)
            version = re.search(r'(?:Unreal Engine|Unity) ([45]\.\d+|6000\.\d+)\b', readme[:400])
            if version:
                extra.setdefault('engine_version', version[1])
        paths = list(dict.fromkeys([*paths, *(field['path'] for field in fields)]))
        licenses = {}
        authors = self.authors.copy()
        for path in paths:
            header = self.read(path)[:2000]
            spdx = re.search(r'SPDX-License-Identifier:\s*([\w.+-]+)', header)
            if spdx and spdx[1] != self.license:
                licenses[path] = spdx[1]
            owner = re.search(r'(?im)^\s*(?:\*|//)\s*Copyright \(C\) \d{4} (.+)', header)
            if owner and owner[1].strip() not in authors:
                authors.append(owner[1].strip())
        if licenses:
            extra['licenses'] = licenses
        if authors:
            extra['authors'] = authors
        return dict(id=tag, name=title, game_id=game_id, engine=engine, api=api, route='native',
                    license=self.license, paths=paths, reason=reason, match=match, fields=fields, **extra)


def fnv(reader):
    reader.find(MAIN, r'\bh\s*=\s*2166136261u')
    reader.find(MAIN, r'\*\s*16777619u')
    reader.find(MAIN, r'Fnv\([^()]*\.code\s*,[^()]*\.code_size\)')


def ue_motion(r, path=MOTION):
    r.find(path, r'32767\.0\s*/\s*65535\.0')
    r.find(path, r'0\.499\s*\*\s*0\.5')
    r.find(path, r'\b(?:e|encoded)\.x\s*>\s*0')
    encoding = 'linear'
    if path == MOTION and 'ObjectMode == 1' in r.read(path):
        mode = r.find(HOST, r'\bint objectMode = (\d+);')
        if mode[1] == '1':
            r.find(path, r'sign\(v\) \* v \* v \* 0\.5')
            encoding = 'signed-square-half'
        elif mode[1] != '0':
            raise ValueError(f'{r.repo}: changed default object motion')
    if path == PREPARE:
        r.find(path, r'return -velocity \* float2\(0\.5, -0\.5\) \* ViewSize')
    else:
        r.find(path, r'-v \* float2\(0\.5 \* Size\.x, -0\.5 \* Size\.y\)')
    return r.field('motion', path, r'^\s*(?:Motion|OutMotion)\[id\]\s*=',
                   'UE object velocity with camera reprojection for unwritten pixels',
                   detail={'channels': 'xy', 'bias': '32767/65535', 'divisor': 0.2495, 'post_decode': encoding,
                           'input': 'current-minus-previous-ndc', 'output': 'previous-minus-current-pixels',
                           'scale': [-0.5, 0.5], 'matrix': 'row-vector-clip-to-prev'})


def ue4_dx11(r):
    host = 'src/upscaler11.cpp'
    motion = 'src/motion11.hlsl'
    paths = (host, motion, MAIN, 'src/dxbc.hpp', COMMON, FINDINGS)
    facts = temporal({file: r.read(file) for file in paths}, r.game[0])
    inputs = facts['inputs']
    history = facts['history']
    _, clip, jitter, origin, size = facts['view_offsets']
    for variant, digest in zip(('taa', 'taau'), facts['fnv1a32']):
        match = shader('cs', variant, identity(digest), bindings={'srv_formats': inputs, 'uav_formats': [10]},
                       timing='before-dispatch', steam_build=facts['build'])
        fields = [r.slot(role, host, rf'{name}\s*=\s*Res\(dev,\s*b\.srv\[{slot}\]', slot, inputs[slot])
                  for role, name, slot in [('color', 'color', 1), ('depth', 'depth', 2), ('motion', 'velocity', 3)]]
        fields += [r.slot('history', FINDINGS, rf't{history} history', history, inputs[history]),
                   r.slot('pass', host, r'output\s*=\s*Res\(dev,\s*b\.uav0', 0, 10, 'uav'),
                   r.cb('camera', host, r'kViewClipToPrevClip\s*=', 'clip-to-prev', [1, clip], vectors='row'),
                   r.cb('jitter', host, r'kViewJitter\s*=', 'ndc+-', [1, jitter]),
                   r.cb('dimensions', host, r'kViewSize\s*=', 'float2', [1, size], origin_bytes=origin),
                   ue_motion(r, motion)]
        yield r.entry('dx11-' + variant, 'dx11', 'UE4 TAA before dispatch, excluding camera-cut placeholder views.',
                      match, fields, *paths)


def ue4_view(r):
    # The host resolves this by root parameter, not by a reflected register.
    m = r.find(HOST, r'ReadConstantsUpTo\(cl, s\.compute, (\d+), view\.data\(')
    root = int(m[1])
    for role, name, value in [('camera', 'ClipToPrevClip', 'clip-to-prev'),
                              ('dimensions', 'Size', 'float2'), ('jitter', 'Jitter', 'ndc+-')]:
        m = r.find(HOST, rf'kView{name}\s*=\s*(\d+)')
        words = [root, int(m[1])]
        if role == 'dimensions':
            words.append(int(r.find(HOST, r'kViewRectMin\s*=\s*(\d+)')[1]))
        yield r.field(role, HOST, m, value, 'binding', 96, method='shader.root-cbv', words=words,
                      detail={'root_cbv': root, 'offset_bytes': int(m[1]), 'buffer': 'View'})


def ue4_dx12(r):
    main = r.key('kTaaMain')
    first = r.find(HOST, r'color = Bound\(cl, s\.compute, 0, (\w+)\), depth = Bound\(cl, s\.compute, 0, (\w+)\)')
    callisto = r.family == 'Callisto'
    detail = {'srv_table': 0, 'uav_table': 2}
    if callisto:
        velocity = r.key('kTaaVelocityPass')
        slot = r.find(HOST, r'engineVelocity\s*=\s*Bound\(cl, s->compute, 0, (\d+)\)')
        raw = [r.slot('depth', FINDINGS, r'cs1f086929.*t0 depth', 0),
               r.slot('motion', HOST, slot, slot[1], storage_format=35), ue_motion(r)]
        yield r.entry('velocity', 'dx12', 'Original engine velocity before dilation on the resolve command list.',
                      shader('cs', 'velocity-dilation', velocity, srv_table=0), raw, MAIN, COMMON)
        detail['velocity_source'] = velocity
        positions = [int(r.find(COMMON, rf'\b{name} = (\d+)')[1])
                     for name in (first[1], first[2], 'kTaaOutputReg', 'kTaaHistoryReg')]
        fields = [r.slot('color', HOST, first, positions[0]), r.slot('depth', HOST, first, positions[1]),
                  r.slot('pass', HOST, r'output = Bound\(cl, s.compute, 2, kTaaOutputReg', positions[2], kind='uav'),
                  r.slot('history', HOST, r'history = Bound\(cl, s.compute, 2, kTaaHistoryReg', positions[3], kind='uav'),
                  r.slot('history', FINDINGS, r'cs1bf8ea52 resolve.*t5 prev history', 5)]
    else:
        pair = r.find(HOST, r'velocity = Bound\(cl, s\.compute, 0, (\d+)\), output = Bound\(cl, s\.compute, 2, (\d+)\)')
        fields = [r.slot('color', HOST, first, first[1]), r.slot('depth', HOST, first, first[2], storage_format=19),
                  r.slot('motion', HOST, pair, pair[1], storage_format=11 if r.family == 'Stray' else 35),
                  r.slot('pass', HOST, pair, pair[2], kind='uav'),
                  r.slot('history', FINDINGS, r't5[^\n]*history', 5, storage_format=10), ue_motion(r)]
    fields.extend(ue4_view(r))
    yield r.entry('dx12-taa', 'dx12', 'UE4 active view at TAA resolve with the original output and history.',
                  shader('cs', 'taa', main, **detail), fields, COMMON, MAIN)
    if not callisto:
        permutation = r.find(FINDINGS, r'TAAU? is another permutation:\s*\W*cs([a-f0-9]{8})')
        yield r.entry('dx12-taau', 'dx12', 'Reduced-resolution TAAU uses the same registers as full resolution.',
                      shader('cs', 'taau', identity(permutation[1]), **detail), fields, COMMON, MAIN, FINDINGS)



def tsr(r):
    # UE 5.6 links the depth pass through RejectShading, 5.2 through
    # DecimateHistory, and 5.3 through DecimateHistory plus an extra image.
    reunion = r.family == 'Reunion'
    final_update = r.family == 'Nobody'
    detail = {'srv_table': 0, 'uav_table': 1}
    head = r.key('kTsrDilateVelocity')
    depth = r.find(HOST, r'const resource depth = Bound\(cl, s.compute, 0, (\d+)\);')
    velocity = r.find(HOST, r'const resource velocity = Bound\(cl, s.compute, 0, (\d+)\);')
    fields = [r.slot('depth', HOST, depth, depth[1], storage_format=19),
              r.slot('motion', HOST, velocity, velocity[1], storage_format=11, unwritten='camera-reprojection'),
              ue_motion(r)]
    for role, pattern, reading in [('dimensions', r'ReadConstants\(cl, st, (\d+), (\d+), size, 2\)', 'float2'),
                                   ('jitter', r'ReadConstants\(cl, s.compute, (\d+), (\d+), jitter, 2\)', 'pixels++')]:
        m = r.find(HOST, pattern)
        words = [int(m[1]), int(m[2])]
        if role == 'dimensions':
            words.append(int(r.find(HOST, r'ReadConstants\(cl, st, 2, (\d+), reinterpret_cast<float\*>\(min\)')[1]))
        fields.append(r.field(role, HOST, m, reading, 'binding', 96, method='shader.root-cbv', words=words,
                              detail={'root_cbv': int(m[1]), 'offset_bytes': int(m[2])}))
    view = r.find(HOST, r'ReadConstants(?:UpTo)?\(cl, s.compute, (\d+), (?:0, )?view\.data\(')
    position = r.find(HOST, r'kKnownClipToPrevClip\s*=\s*(-?\d+)')
    if int(position[1]) >= 0:
        fields.append(r.field('camera', HOST, position, 'clip-to-prev', 'binding', 96,
                              method='shader.root-cbv', words=[int(view[1]), int(position[1])],
                              detail={'root_cbv': int(view[1]), 'offset_bytes': int(position[1]), 'vectors': 'row'}))
    else:
        fields.append(r.field('camera', HOST, r'void FindClipToPrevClip\(', 'Locate clip-to-previous by adjacent jitter rows',
                              detail={'root_cbv': int(view[1]), 'jitter_delta_bytes': 128}))
    yield r.entry('tsr-dilate', 'dx12', 'Read raw object velocity and depth before TSR dilation. A clear velocity needs camera motion.',
                  shader('cs', 'tsr-dilate', head, **detail), fields, MAIN, COMMON)
    link_name = 'RejectShading' if reunion else 'DecimateHistory'
    link = r.key('kTsr' + link_name)
    source = r.find(HOST, r'const resource dilated = Bound\(cl, s.compute, 0, (\d+)\);')
    target = r.find(HOST, r'const resource out = Bound\(cl, s.compute, 1, (\d+)\);')
    edge = {'producer': head, 'input_srv': int(source[1]), 'producer_uav': int(target[1])}
    fields = [r.field('pass', HOST, source, 'Associate the dilation output by resource identity', detail=edge)]
    if reunion:
        fields += [r.slot('color', FINDINGS, r'RejectShading .+u4 rgba16f', 4, kind='uav',
                          layer='scene-with-translucency')]
    elif final_update:
        edge['next_uav'] = int(r.find(HOST, r'const resource next = Bound\(cl, s.compute, 1, (\d+)\)')[1])
        edge['update_srv'] = int(r.find(HOST, r'const resource linked = Bound\(cl, s.compute, 0, (\d+)\)')[1])
    yield r.entry('tsr-link', 'dx12', 'Follow the same live image across command lists before accepting a TSR chain.',
                  shader('cs', 'tsr-' + slug(link_name), link, **detail), fields, MAIN, COMMON)
    src = r.find(HOST, r's\.chain\.color = CopyInput\(cl, Bound\(cl, s.compute, 0, (\d+)\)')
    fields = [r.slot('color', HOST, src, src[1], layer='composited' if reunion else 'before-translucency')]
    if not reunion:
        fields.append(r.field('color', HOST, r'trans = Bound\(cl, s.compute, 0, 1\)',
                              'Composite separate translucency over scene color', detail={'scene_srv': 0, 'translucency_srv': 1}))
    update = r.key('kTsrUpdateHistory')
    output = r.find(HOST, r'const resource output = Bound\(cl, s.compute, 1, (\d+)\);')
    if final_update:
        fields += [r.slot('history', FINDINGS, r'UpdateHistory.*t8 previous history', 8),
                   r.slot('pass', HOST, output, output[1], kind='uav')]
    else:
        fields.append(r.slot('history', FINDINGS, r'UpdateHistory.*u0 history', 0, kind='uav'))
    yield r.entry('tsr-update', 'dx12', 'TSR update color is valid for the matched dilation chain only.',
                  shader('cs', 'tsr-update', update, link=link, **detail), fields, MAIN, COMMON)
    if not final_update:
        fields = [r.slot('history', FINDINGS, r'ResolveHistory.*t0 history', 0),
                  r.slot('pass', HOST, output, output[1], kind='uav')]
        yield r.entry('tsr-resolve', 'dx12', 'Resolve the history into the display image, excluding the half-size copy.',
                      shader('cs', 'tsr-resolve', r.key('kTsrResolveHistory'), producer=update, **detail), fields, MAIN, COMMON)


def quarry(r):
    r.find(PROBE, r'memcpy\(&k, p \+ 4, 8\)')
    r.find(PROBE, r'g_api != device_api::d3d12 \|\| !IsTaau\(st.cs\)')
    keys = r.find(PROBE, r'kTaauShaders\[\]\s*=\s*\{([^}]+)\}')
    shaders = [identity(h, 'dxbc-digest64-le') for h in re.findall(r'0x([0-9a-fA-F]{16})ull', keys[1])]
    if not shaders:
        raise ValueError('Missing TAAU permutations')
    games = [('TheQuarry-Win64-Shipping.exe', 'The Quarry')]
    paths = [PROBE, PREPARE, FINDINGS]
    if r.repo == 'DarkPicturesDLSS':
        paths.append('src/games.hpp')
        tab = r.find(paths[-1], r'#if defined\(QDLSS_DARK_PICTURES\)([\s\S]*?)#else')
        games = re.findall(r'\{L"([^"]+\.exe)", "([^"]+)"', tab[1])
        if not games:
            raise ValueError('Missing Dark Pictures executable table')
    fields = []
    for role, variable in [('color', 'color'), ('depth', 'depth'), ('motion', 'velocity'), ('pass', 'output')]:
        m = r.find(PROBE, rf'{variable} = ResolveTableSlot\(dev, st, true, Slot::(srv|uav), (\d+)\)')
        fields.append(r.slot(role, PROBE, m, m[2], kind=m[1]))
    fields.append(r.slot('history', FINDINGS, r't5 \| [^\n]*?history', 5, storage_format=10))
    for role, name, value in [('dimensions', 'f.renderW = static_cast<uint32_t>(', 'float2'),
                              ('jitter', 'f.jitterX = ', 'pixels++'), ('camera', 'memcpy(f.clipToPrevClip, ', 'clip-to-prev')]:
        m = r.find(PROBE, re.escape(name) + r'row\(cb(\d+), (\d+)\)')
        fields.append(r.cb(role, PROBE, m, value, [int(m[1]), int(m[2]) * 16]))
    m = r.find(PROBE, r'memcpy\(&cameraCut, row\(cb(\d+), (\d+)\) \+ (\d+), 4\)')
    fields += [r.cb('reset', PROBE, m, 'flag', [int(m[1]), int(m[2]) * 16 + int(m[3]) * 4], active='nonzero'),
               r.field('reset', PROBE, r'f.reset = DetectCameraCut', 'Combine the cut flag with camera position and forward changes'),
               r.field('dimensions', PROBE, r'f.outW = .*row\(cb0, 24\)', 'Output rectangle from float4 min/max',
                       'binding', 96, detail={'cbv': 0, 'offset_bytes': 384}),
               ue_motion(r, PREPARE),
               r.field('motion', PREPARE, r'const bool stale =', 'Replace stale object velocity with camera motion when the rejection threshold is active'),
               r.field('pass', PROBE, r'bool IsTaau\(', 'Unknown permutations require active temporal feedback and upscaling')]
    for exe, title in games:
        game = (slug(title), title)
        yield r.entry(game[0] + '-taau', 'dx12', 'UE 4.26 TAAU inputs at dispatch. The color format varies by title.',
                      shader('cs', 'taau', shaders), fields, *paths, game=game, executables=[exe], engine_version='4.26')
        if title == 'House of Ashes':
            marker = r.find(FINDINGS, r'UI compositing.*PS .([a-f0-9]{16}).')
            textures = r.find(FINDINGS, r'BGRA8 UI texture .*t0.*finished scene .*t1.*RGB10A2')
            r.find(FINDINGS, r'back buffer.*HUD-less colour and UI buffers')
            yield r.entry('house-of-ashes-ui', 'dx12', 'The final composite reads the separate UI and the graded scene.',
                          shader('ps', 'ui-composite', identity(marker[1], 'dxbc-digest64-le')),
                          [r.slot('ui', FINDINGS, textures, 0, storage_format=87),
                           r.slot('hudless', FINDINGS, textures, 1, value='srv.display', storage_format=24)],
                          PROBE, game=game, executables=[exe])


def dead_island(r):
    path = 'src/fsr2dlss.cpp'
    known = r.find(path, r'kKnownIds\[6\]\s*=\s*\{([^}]+)\}')
    keys = [identity(x) for x in re.findall(r'0x([a-f0-9]{8})', known[1])]
    sequence = ['luminance', 'prepare', 'reconstruct', 'depth-clip', 'lock', 'accumulate']
    if len(keys) != len(sequence):
        raise ValueError('Review updated FSR2 pass sequence')
    for index, (name, key) in enumerate(zip(sequence, keys)):
        m = r.find(FINDINGS, 'cs' + key['hash'])
        fields = []
        for role, parameter in {0: [('color', 'kPyramidColor')], 2: [('motion', 'kReconMotion'), ('depth', 'kReconDepth')],
                                5: [('pass', 'kAccumulateOutput')]}.get(index, []):
            slot = r.find(path, rf'{parameter} = (\d+)')
            site = r.find(path, rf'Bound\(cl, s->compute, \w+, {parameter},' if index != 5
                          else rf'Bound\(cl, s\.compute, \w+, {parameter},')
            fields.append(r.slot(role, path, site, slot[1], kind='uav' if role == 'pass' else 'srv'))
        if index == 1:
            fields.append(r.slot('color', FINDINGS, m, 0))
        if index in (3, 4):
            fields.append(r.field('pass', FINDINGS, m, 'Intermediate FSR 2 ' + name + ' stage', 'hint', 80))
        if index == 5:
            fields += [r.slot('history', FINDINGS, r'accumulate.*t3 history', 3),
                       r.field('sr', path, r'kCbParam = 2', 'fsr2', 'binding', 96, method='shader.root-cbv',
                               words=[2, 0], detail={'root_constants': 2, 'dwords': 37}),
                       r.field('dimensions', path, r'rw = cb\[0\]', 'uint2', 'binding', 96,
                               method='shader.root-cbv', words=[2, 0],
                               detail={'root_constants': 2, 'render_offset_bytes': 0, 'display_offset_bytes': 8}),
                       r.field('jitter', path, r'memcpy\(jitter, cb \+ 10, 8\)', 'pixels++', 'binding', 96,
                               method='shader.root-cbv', words=[2, 40],
                               detail={'root_constants': 2, 'offset_bytes': 40}),
                       r.field('reset', path, r'frameIndex = cb\[7\]', 'counter', 'binding', 96,
                               method='shader.root-cbv', words=[2, 28], detail={'root_constants': 2}),
                       r.field('reset', path, r'frameIndex < g_lastFrameIndex', 'Reset on counter wrap, zero or changed extent',
                               detail={'root_constants': 2, 'offset_bytes': 28}),
                       r.field('motion', path, r'in.motionScaleX =', 'Scale UV velocity by the active render size unless configured for pixels')]
        yield r.entry('fsr2-' + name, 'dx12', 'Captured FSR 2 permutation in command-list order, correlated by constants and active sizes.',
                      shader('cs', 'fsr2-' + name, key, index=index, srv_table=1, uav_table=0),
                      fields, MAIN, path, FINDINGS)
    raw = r.find(FINDINGS, r'cs([0-9a-f]{8}) converts UE velocity')
    yield r.entry('ue-velocity', 'dx12', 'The game converts object velocity and camera depth to the FSR input before reconstruction.',
                  shader('cs', 'velocity-conversion', identity(raw[1])),
                  [r.slot('depth', FINDINGS, raw, 0), r.slot('motion', FINDINGS, raw, 1, storage_format=35),
                   r.slot('motion', FINDINGS, raw, 0, kind='uav', storage_format=34)], MAIN)
    taa = r.find(FINDINGS, r"UE's own TAA .*?\*\*cs([0-9a-f]{8})")
    yield r.entry('fsr-off-taa', 'dx12', 'Native TAA with FSR disabled. The View buffer was not identified on this path.',
                  shader('cs', 'taa', identity(taa[1])),
                  [r.slot('color', FINDINGS, 't1 scene colour', 1), r.slot('depth', FINDINGS, 't2 depth r32g8x24', 2),
                   r.slot('motion', FINDINGS, 't3 velocity rg16unorm', 3),
                   r.slot('history', FINDINGS, 't6 history rgba16f', 6),
                   r.slot('pass', FINDINGS, 't6 history rgba16f; u0 output', 0, kind='uav')], MAIN)



def ue_layers(r):
    path = 'src/framegen.cpp'
    host = 'src/fsr2dlss.cpp' if r.family == 'DeadIsland2' else HOST
    r.find(host, r'FrameGenSetCamera\(')
    r.find(path, r'IsUiFormat\(d.texture.format\)')
    r.find(path, r'sd.texture.format != g_bbFormat')
    matrices = {}
    for symbol in ('TranslatedWorldToClip', 'RelativeWorldToClip', 'ViewToTranslatedWorld', 'ViewToClip', 'ViewToClipNoAA'):
        matrices[symbol] = int(r.find(path, rf'\bk{symbol} = (\d+)')[1])
    fields = [r.field('hudless', path, r'cl->copy_resource\(src, g_hudlessTex\)',
                      'Copy the source of a full-size same-format transfer before the HDR UI composite',
                      detail={'requires': 'current-frame copy matching swapchain extent and format'}),
              r.field('ui', path, r'l->uiLayer = r;', 'Last full-size 8-bit RGBA or BGRA target on the same command list',
                      detail={'rtv': 0, 'requires': 'usable alpha'}),
              r.field('layers', path, r'void CheckUiRow\(', 'Test the candidate alpha row before trusting the UI mask'),
              r.field('camera', path, r'CheckCamera\(view\)', 'Check coherent translated-world and projection matrices',
                      detail={'buffer': 'View', 'offset_bytes': matrices})]
    yield r.entry('hdr-layers', 'dx12', 'The HDR copy and UI layer are dynamic evidence. An SDR frame can lack the copy.',
                  {'pass': 'hdr-composite', 'timing': 'before-copy'}, fields, host)
    if r.family in ('Stray', 'TrueColors', 'Callisto'):
        guide = 'src/guide.hlsl'
        fields = [r.field('pass', host, r'!IsHdrColor\(f\[0\]\) \|\| !IsNormalFormat\(f\[1\]\)',
                          'Associate the base pass MRTs by dimensions, typed formats and TAA view',
                          detail={'color_rtv': 0, 'normal_rtv': 1, 'material_rtv': 2, 'albedo_rtv': 3}),
                  r.field('sr', guide, r'NormalOut\[id\] = float4\(N, roughness\)',
                          'Derive reconstruction guides from world normals and material channels',
                          detail={'normal': 'rgb-unorm-to-signed', 'metallic': 'r', 'specular': 'g', 'roughness': 'b'})]
        yield r.entry('rr-guides', 'dx12', 'The base pass guides are associated with the live TAA view before ray reconstruction.',
                      {'pass': 'base-pass', 'stage': 'ps'}, fields, host)


def stage_tour(r):
    render = 'src/render.cpp'
    r.find(MAIN, r'FindClass\("DLSS", "DLSSRenderPass/PassData"\)')
    r.find(MAIN, r'FindMethod\(texture, "GetNativeTexturePtr"')
    fields = []
    for role, member in [('color', 'In'), ('depth', 'Depth'), ('motion', 'Motion'), ('pass', 'Out')]:
        field = r.find(MAIN, rf'R.off{member} = FieldOffset\(passData, "(\w+)"\)')
        site = r.find(MAIN, rf'Native\(pd \+ R.off{member}\)')
        fields.append(r.field(role, MAIN, site, field[1], 'binding', 96,
                              detail={'class': 'DLSSRenderPass/PassData', 'resource': 'TextureHandle-to-RTHandle'}))
    fields += [r.field('motion', render, r'in.motionScaleX =', 'Scale the RG16F motion by its own extent and configured signs',
                       detail={'default_sign': [-1, -1]}),
               r.field('depth', render, r'DepthReadFormat\(dd.Format\)', 'Read the depth aspect and copy device Z to R32 float'),
               r.field('jitter', MAIN, r'Code\(R.jitter\).*JitterPhases', 'Use the offsets returned by UpdateJitterMatrix',
                       detail={'default_sign': [-1, -1]}),
               r.field('dimensions', render, r'in.renderWidth =', 'Use the smaller color and depth extents per axis')]
    yield r.entry('urp-execute-pass', 'dx11', 'Unity URP passes live textures to the render graph. Resolve the managed field names at runtime.',
                  {'pass': 'DLSSRenderPass.ExecutePass', 'timing': 'render-thread-event'}, fields, MAIN, render, engine='Unity')


def digimon(r):
    key = r.key('kTaaPs', HOST)
    color = r.find(HOST, r'colorRes = ViewResource\(ps.psSrv\[(\d+)\]\)')
    depth = r.find(FINDINGS, r't(\d+) \*\*linear depth\*\* \(r32f\)')
    r.find(HOST, rf'srvs\[2\] = \{{[^\n]*ps\.psSrv\[{depth[1]}\]\.handle')
    r.find(MOTION, r'float depth = LinearDepth\[id.xy\]')
    r.find(MOTION, r'wCameraPosition\.xyz \+ ray \* depth')
    r.find(MOTION, r'dot\(world, PrevColumn\(3\)\)')
    # Reflection names both temporal matrices. The producing shader uses
    # the same row-vector convention for this frame and the following one.
    slot = r.find(FINDINGS, r'cbuffer \$Params \(b(\d+), (\d+) bytes')
    previous = r.find(FINDINGS, r'TemporalAAPrevViewProj\x60 (\d+)')
    current = r.find(FINDINGS, r"TemporalAADepthViewProj\x60 (\d+) \(= this frame's view-proj; becomes next frame's Prev\)")
    r.find(MOTION, rf'cbuffer Params : register\(b{slot[1]}\)')
    r.find(MOTION, rf'float4 PrevViewProj\[4\];\s*// {previous[1]}:')
    r.find(HOST, rf'ps\.psCb{slot[1]}\.offset / 16')
    offsets = [int(current[1]), int(previous[1])]
    if any(offset % 16 or offset + 64 > int(slot[2]) for offset in offsets) or abs(offsets[0] - offsets[1]) < 64:
        raise ValueError(f'{r.src.project}: inconsistent temporal VP layout')
    fields = [r.slot('color', HOST, color, color[1], storage_format=26),
              r.slot('depth', FINDINGS, depth, depth[1], 41, value='srv.x.linear',
                     encoding='linear', units='view-space', projection='current-vp'),
              r.slot('history', FINDINGS, r't2 history rgba16f', 2, storage_format=9),
              r.slot('pass', HOST, r'targetRes = ViewResource\(ps.rtv0\)', 0, kind='rtv'),
              r.cb('camera', FINDINGS, current, 'vp-prev', [int(slot[1]), *offsets], vectors='row',
                   position_bytes=16, right_bytes=32, up_bytes=48, front_bytes=64, source='bound-ring-range'),
              r.field('motion', MOTION, r'MotionOut\[id.xy\]', 'Reproject linear-depth camera rays through previous VP, without object velocity',
                      detail={'output': 'previous-minus-current-pixels', 'reject': 'nonpositive-w', 'y': 'down'}),
              r.field('jitter', HOST, r'SampleOffset\(index, &sx, &sy\)', 'The add-on supplies the sample offset; the game projection jitter is zero')]
    yield r.entry('taa', 'dx11', 'The original pixel pass reconstructs motion from camera constants and linear depth.',
                  shader('ps', 'taa', key, previous_depth_srv=3, history_rtv=1, history_depth_rtv=2), fields,
                  MAIN, engine=None)
    yield r.entry('stretch', 'dx11', 'Use only the stretch fed by the same-frame scene before UI.',
                  shader('ps', 'stretch', r.key('kBlitPs', HOST)),
                  [r.slot('color', HOST, r'srcRes = ViewResource\(ps.psSrv\[0\]\)', 0, score=88)], MAIN, engine=None)
    yield r.entry('tonemap', 'dx11', 'The HDR to display conversion precedes UI composition.',
                  shader('ps', 'tonemap', r.key('kTonemapPs', HOST)),
                  [r.field('hudless', HOST, 'bool OnTonemap', 'Capture the color target after the matching draw',
                           detail={'rtv': 0})], MAIN, engine=None)


def dying_light(r):
    def draw(tag, key, reason, fields):
        return r.entry(tag, 'dx11', reason, shader('ps', tag, r.key(key, HOST)), fields, HOST, MAIN, engine=None)
    yield draw('compose', 'kComposePs', 'The pre-tonemap scene and its exposure precede the SMAA stages.',
               [r.slot('color', FINDINGS, r'psdfdd12d2.*t0 HDR scene', 0, storage_format=26)])
    yield draw('edge', 'kEdgePs', 'The original scene depth is the depth-stencil target of the edge pass.',
               [r.field('depth', HOST, r'g_depthRes = ViewResource\(ps.dsv\)', 'dsv', 'binding', 96,
                        detail={'storage_format': 19, 'encoding': 'reversed-infinite', 'same_frame': True})])
    weights = [r.cb('jitter', HOST, r'b2.offset \+ 488', 'ndc-+', [2, 488, 504]),
               r.cb('dimensions', HOST, r'b2.offset \+ 224', 'float2', [2, 232]),
               r.field('camera', HOST, r'g_tanHalfFovY = 1.0f / p', 'Reciprocal projection Y scale gives tan of half vertical FOV',
                       detail={'cbv': 2, 'offset_bytes': 500})]
    yield draw('weights', 'kWeightsPs', 'SMAA weights use the actual jittered projection from this frame.', weights)
    yield draw('smaa-t2x', 'kResolvePs', 'Read the original UV velocity, current graded color and history at temporal resolve.',
               [r.slot('motion', HOST, r'motionRes = ViewResource\(ps.psSrv\[0\]\)', 0, storage_format=34),
                r.slot('color', HOST, r'gradedRes = ViewResource\(ps.psSrv\[1\]\)', 1),
                r.slot('history', FINDINGS, r'ps417d6be2.*t2 history', 2),
                r.slot('pass', HOST, r'targetRes = ViewResource\(ps.rtv0\)', 0, kind='rtv'),
                r.field('motion', HOST, r'in.motionScaleX = -static_cast', 'Current minus previous UV to previous pixels',
                        detail={'scale': ['-width', '-height']})])


def _shader_code(text):
    # Keep line numbers and positions in sync with the source references.
    return re.sub(r'//[^\n]*|/\*.*?\*/', lambda m: re.sub('[^\n]', ' ', m[0]), text, flags=re.S)


def _aw_depth(r, path, effect):
    # The two passes share a render extent, but normalize their rays differently.
    # Match the layout itself before reporting offsets from implicit HLSL packing.
    code = _shader_code(r.read(path))

    def match(pattern):
        hit = re.search(pattern, code)
        if not hit:
            raise ValueError(f'{path}: review changed view-depth evidence {pattern[:72]}')
        return hit

    header = r'cbuffer\s+Globals\s*:\s*register\(b(\d+)\)\s*\{\s*'
    slot = match(r'Texture2D<float(4?)>\s+g_sLinearDepthBufferTex\s*:\s*register\(t(\d+)\)')
    match(r'float2\s+uv\s*=\s*svPos\.xy\s*/\s*g_vRenderRes\s*;')
    sample = match(r'float\s+depth\s*=\s*g_sLinearDepthBufferTex\.Sample\(g_sLinearDepthBuffer,\s*uv\)(\.x)?\s*;')
    if bool(slot[1]) != bool(sample[1]):
        raise ValueError(f'{path}: review changed depth channel')
    shared = dict(depth_evidence_version=DEPTH_EVIDENCE_VERSION, encoding='linear', channels='x',
                  sample_line=r.line(path, sample))
    if effect == 'shadow':
        matrices = ('WorldToView', 'ViewToWorld', 'ViewToClip', 'ClipToView', 'WorldToClip', 'ClipToWorld')
        prefix = ''.join(r'row_major\s+float4x4\s+g_m' + name + r'\s*;\s*' for name in matrices)
        cbv = match(header + prefix + r'float4\s+g_vViewPoint\s*;\s*float\s+g_fInvNear\s*;\s*float\s+g_fFar\s*;\s*'
                    r'float2\s+g_vScreenRes\s*;\s*float2\s+g_vInvScreenRes\s*;\s*float2\s+g_vRenderRes\s*;')
        inv_near = len(matrices) * 64 + 16
        size_offset = inv_near + 2 * 4 + 2 * 8
        position = match(r'float3\s+viewPos\s*=\s*\(depth\s*\*\s*viewRay\.xyz\)\s*\*\s*g_fInvNear\s*;')
        match(r'float4\s+viewRay\s*:\s*TEXCOORD0\b')
        value = 'srv'
        shared.update(units='ray-multiplier', view_z='sample * ray.z * inverse_near')
        # These matrices are declared, but the shadow calculation does not
        # consume world-to-clip. Do not assign a temporal camera reader.
        reconstruction = dict(ray='TEXCOORD0.xyz', cbv=int(cbv[1]), inverse_near_offset=inv_near,
                              declared_row_major={'view_to_clip': 128, 'world_to_clip': 256},
                              requires='Use the interpolated ray and inverse near plane from this draw.')
    else:
        cbv = match(header + r'float2\s+g_vRenderRes\s*:\s*packoffset\(c(\d+)\.([xz])\)\s*;')
        size_offset = int(cbv[2]) * 16 + 'xyzw'.index(cbv[3]) * 4
        position = match(r'float3\s+p\s*=\s*depth\s*\*\s*viewRay\s*/\s*viewRay\.z\s*;')
        match(r'float3\s+viewRay\s*:\s*TEXCOORD0\b')
        value = 'srv.x.linear'
        shared.update(units='view-space', view_z='sample')
        reconstruction = dict(ray='TEXCOORD0.xyz / TEXCOORD0.z',
                              requires='A matching scene projection is needed to recover device depth.')
    return [r.slot('depth', path, slot, slot[2], value=value, **shared),
            r.cb('dimensions', path, match(r'float2\s+g_vRenderRes\b'), 'float2',
                 [int(cbv[1]), size_offset], extent='render'),
            r.field('depth', path, position, 'Reconstruct the view-space position along the interpolated ray',
                    detail=reconstruction)]


def dxbc_depth(r):
    fallen = r.family == 'FallenOrder'
    path = 'src/addon.cpp' if fallen else 'src/addon/shader_replace.cpp'
    api = 'dx11' if fallen else 'dx12'
    r.find(path, r'device_api::d3d' + api[2:])
    r.find(path, r'DXBC container hash')
    if fallen:
        passes = [('Gtao', 'gtao', 'ao'), ('Shadows', 'shadow', 'shadow')]
    else:
        passes = [('Shadow', 'shadow_buffer', 'shadow'), ('Spot', 'deferred_spotlight', 'spotlight')]
    for key, filename, effect in passes:
        source = r.read(path)
        if fallen:
            pattern = r'\{((?:0x[\da-fA-F]{2},?\s*){16})\},\s*\d+, Feature::' + key
        else:
            source = r.find(path, rf'k{key}Variants\[\] = \{{([\s\S]+?)\n\}};')[1]
            pattern = r'\{((?:0x[\da-fA-F]{2},?\s*){16})\}'
        hashes = []
        for match in re.finditer(pattern, source):
            octets = bytes(int(v, 16) for v in re.findall(r'0x([\da-fA-F]{2})', match[1]))
            hashes.append(identity(octets[:8][::-1].hex(), 'dxbc-digest64-le'))
        if not hashes:
            raise ValueError(f'{r.repo}: original DXBC variants not found for {effect}')
        hlsl = 'src/shaders/' + filename + '.hlsl'
        if fallen:
            slot = r.find(hlsl, r'SceneDepth\s*:\s*register\(t(\d+)\)')
            fields = [r.slot('depth', hlsl, slot, slot[1], encoding='device-z')]
        else:
            fields = _aw_depth(r, hlsl, effect)
        yield r.entry(effect, api, 'The replacement reads original scene depth at the original pixel-shader register.',
                      shader('ps', effect, hashes), fields, path, engine=UE if fallen else None)


def tweaks(r):
    api = engine = None
    targets = [r.game]
    paths = [MAIN]
    fields = []
    reason = 'The graphics controls do not expose a scene texture or a temporal pass.'
    if r.family == 'AW':
        yield from dxbc_depth(r)
        return
    if r.family == 'FallenOrder':
        yield from dxbc_depth(r)
        paths = ['src/addon.cpp']
        engine, api = UE, 'dx11'
        fields.append(r.field('sr', paths[0], r'Drive\(L"r.TemporalAA.Upsampling"', 'TAA upsampling below 100% screen percentage', 'hint', 75))
    elif r.family == 'RE6':
        api = 'dx9'
        reason = 'The camera inspection reports FoV, position and target. It does not supply a projection matrix.'
        fields = [r.field('camera', MAIN, r'g_watch\[0\] = g_cameraCtrl', 'Camera-controller fields', 'hint', 74,
                          detail={'object': 'uCameraCtrl', 'fov_bytes': 76, 'position_bytes': 80, 'target_bytes': 112})]
    elif r.family == 'Resonance':
        paths = ['src/camera.h', 'src/rr.h']
        reason = 'The add-on adjusts a vertical field of view and switches native ray reconstruction via settings.'
        fields = [r.field('camera', paths[0], 'vertical FOV', 'Vertical FOV in radians, without matrix or frame association', 'hint', 70),
                  r.field('sr', paths[1], 'AntiAliasing DLSSD', 'Native ray reconstruction option', 'hint', 70)]
    elif r.family == 'BtS':
        api, engine = 'dx11', 'Unity'
        reason = 'A full-frame resolve identifies the UI, or the scene can be compared before and after UI draws.'
        fields = [r.field('ui', MAIN, 'g_uiTexture = dst.handle', 'Last full-frame MSAA resolve before present'),
                  r.field('layers', MAIN, 'const bool split = SplitViews', 'Compare the half-float scene before and after UI')]
    elif r.family == 'StillWakesThe':
        api, engine = 'dx12', UE
        paths = ['src/hdr.cpp', 'src/shaders/lutbuilder.hlsl']
        reason = 'The LUT pass writes a 3D grading table, not the two-dimensional scene or its layers.'
    elif r.repo.startswith('DarkPictures'):
        engine = UE
        paths = ['src/fx.cpp' if r.repo == 'DarkPicturesFX' else PROBE]
        api = 'dx12' if paths[0] == PROBE else None
        targets = [(slug(game), game) for game in ('House of Ashes', 'The Devil in Me', 'Man of Medan', 'Little Hope')
                   if game in r.read('README.md') or game in r.read(paths[0])]
        reason = 'Engine camera-effect or ray-tracing controls expose no temporal textures or camera matrices.'
    else:
        engine = UE
        for role, option in [('jitter', 'r.TemporalAASamples'), ('sr', 'r.NGX.DLSS.Enable'),
                             ('sr', 'r.NGX.DLSS.Preset'), ('sr', 'r.NGX.DLAA.Enable')]:
            # Variable dumps and prefixes alone are not supported settings.
            marker = re.search(r'L"' + re.escape(option) + r'",\s*L"[\d.-]+"', r.read(MAIN))
            if marker:
                fields.append(r.field(role, MAIN, marker, option, 'hint', 72))
        if r.family in ('LiS2', 'LiSRemastered'):
            reason = 'Identify the scene from a current back-buffer snapshot before the second draw.'
            fields.append(r.field('hudless', MAIN, r'\+\+g_uiBackBufferDraws != 2', 'Previous draw on the active back buffer',
                                  detail={'timing': 'before-draw', 'draw': 2}))
            fields.append(r.field('layers', MAIN, r'cmd->copy_resource\(back, g_pass.scene\)', 'Compare that snapshot with the final image'))
        elif fields:
            reason = 'These are engine settings, without an observed frame value or a bound image.'
        else:
            r.find(MAIN, r'L"r\.[A-Za-z]')
    for game in targets:
        yield r.entry('controls-' + game[0], api, reason, {}, fields, *paths, 'README.md', engine=engine, game=game)



# Only original replacement targets carry a game CRC in the shader filename.
# A shader model alone does not distinguish D3D11 from D3D12 for SM5.0.
REPLACEMENT = re.compile(r'^src/games/([^/]+)/(.+?)?0x([0-9a-f]{8})\.(ps|cs)_(\d)_(\d)\.hlsl$', re.I)
TEXTURE = re.compile(r'^[ \t]*Texture2D(?:<[^>\n]+>)?\s+(\w+)\s*:\s*register\(\s*t(\d+)(?:\s*,\s*space(\d+))?\s*\)', re.M)
ROLE_NAMES = {
    'depth': ('depth', 'depthbuffer', 'depthtexture', 'depthtex', 'depthsrv', 'depthsurface',
              'depthmap', 'depthsampler', 'depthstencil', 'depthopaque', 'viewspacedepthtexture',
              'scenedepth', 'scenedepthtexture', 'scenedepthtex', 'readonlydepth', 'inputtexturedepth',
              'smpldepthtex', 'gbuffertexturedepth', 'lineardepthsampler', 'renderdepthbufferascolourt',
              'texdepth', 'texdepthraw', 'tdepthmap', 'tmapdepthinx', 'sdepth', 'tscenedepth',
              'scenetexturesstructscenedepthtexture', 'sscenedepth'),
    'color': ('scenecolor', 'scenecolortexture', 'scenecolorsrv', 'texturescenecolorhdr', 'inputscenecolor',
              'smplscenetex'),
    'motion': ('motionvector', 'motionvectorstexture', 'velocitytexture', 'velocitytex', 'velocitybuffer',
               'scenevelocitysampler', 'velocity', 'surfacemotionsrv', 'tmapmotion'),
    'history': ('scenecolorpreviousframetexture', 'smplprevscenetex', 'prevframetexture'),
}
ROLES = {name: role for role, names in ROLE_NAMES.items() for name in names}
RENODX_ALIASES = {
    'tombraider2013': ('tomb-raider-2013', 'Tomb Raider (2013)'),
    're4remake': ('resident-evil-4', 'Resident Evil 4 Remake'),
    're7-2r-3r-village': (None, 'RE Engine shared shaders for Resident Evil 7, 2, 3 and Village'),
    'crimsondesert': ('crimson-desert', 'Crimson Desert'),
    'callofjuarez': ('call-of-juarez', 'Call of Juarez'),
    'clairobscur_expedition33': ('clair-obscur-expedition-33', 'Clair Obscur: Expedition 33'),
    'mhwilds': ('monster-hunter-wilds', 'Monster Hunter Wilds'),
    'metaphorrefantazio': ('metaphor-refantazio', 'Metaphor: ReFantazio'),
}


def reno_title(folder, addon, filename):
    if folder == 're7-2r-3r-village' and 'REVillage_' in filename:
        return 'resident-evil-village', 'Resident Evil Village'
    if folder == 'atelierryzadx' and (part := re.search('taa_ryza([123])_', filename, re.I)):
        return 'atelier-ryza-' + part[1] + '-dx', 'Atelier Ryza ' + part[1] + ' DX'
    if folder in RENODX_ALIASES:
        return RENODX_ALIASES[folder]
    description = re.search(r'\bDESCRIPTION\s*=\s*"([^"]+)"', addon)
    name = re.sub('^RenoDX (?:for )?', '', description[1]).strip() if description else folder
    if name.startswith('(') and name.endswith(')'):
        name = name[1:-1]
    return slug(name), name


def _focus_depth(r, path, code, name, detail):
    # A focus-plane comparison locates the depth channel. Neither the
    # focus threshold nor the near marker establishes a device-Z transform.
    sample = re.search(r'\b(\w+)\.x\s*=\s*' + re.escape(name) +
                       r'\.SampleLevel\(PointClamp_s,\s*\w+\.xy,\s*0\)\.x\s*;', code)
    if not sample:
        return
    detail.update(depth_evidence_version=DEPTH_EVIDENCE_VERSION, channels='x', mip=0,
                  sample_line=r.line(path, sample))
    reg = re.escape(sample[1])
    mapping = re.compile(r'\b' + reg + r'\.xx\s*\*\s*FocusDistances\.xz\s*\+\s*FocusDistances\.yw')
    distances = mapping.search(code, sample.end())
    compare = re.compile(r'\b' + reg + r'\.x\s*<\s*FocusPlane\b').search(code, sample.end())
    if not distances or not compare or distances.start() > compare.start():
        return
    # An unrelated use of the same temporary after reassignment is not
    # evidence about the sampled depth. The comparison can overwrite it.
    changed = re.compile(r'\b' + reg + r'(?:\.[xyzw]*x[xyzw]*)?\s*[+\-*/]?=[^;]*;')
    if changed.search(code, sample.end(), compare.start()):
        return
    if not re.search(r'#include\s+"\.\./common\.hlsli"', code):
        return
    folder = PurePosixPath(path).parent.parent
    common = str(folder / 'common.hlsli')
    include = re.search(r'#include\s+"\./(include/CBuffer_CPostFxHDRBloomEffectsParameterProvider\.hlsl)"',
                        _shader_code(r.read(common)))
    if not include:
        return
    constants = str(folder / include[1])
    layout = _shader_code(r.read(constants))
    block = re.search(r'cbuffer\s+CPostFxHDRBloomEffectsParameterProvider\s*:\s*register\(b(\d+)\)\s*\{([^}]*)\}', layout)
    if not block:
        raise ValueError(f'{constants}: review focus constants')
    params = {'FocusDistances': 'float4', 'FocusPlane': 'float'}
    near = re.compile(r'-NearPlane\s*\+\s*' + reg + r'\.x\b').search(code, compare.end())
    if near and not changed.search(code, compare.start(), near.start()):
        params['NearPlane'] = 'float'
    offsets = {}
    for symbol, kind in params.items():
        m = re.search(kind + r'\s+' + symbol + r'\s*:\s*packoffset\(c(\d+)(?:\.([xyzw]))?\)', block[2])
        if not m:
            raise ValueError(f'{constants}: review changed {symbol} packing')
        offsets[symbol] = int(m[1]) * 16 + 'xyzw'.index(m[2] or 'x') * 4
    detail.update(units='focus-plane-domain', focus_compare_line=r.line(path, compare),
                  focus_candidates='sample * FocusDistances.xz + FocusDistances.yw',
                  focus_cbv=int(block[1]), focus_offsets_bytes=offsets, focus_layout=constants,
                  requires='Determine the depth scale and matching scene projection independently of focus settings.')
    if 'NearPlane' in params:
        detail['near_compare_line'] = r.line(path, near)
    return common, constants


def _scene_constants(code):
    # This layout starts with 16-byte vectors and column-major matrices.
    # Stop at any declaration with different or unknown packing.
    block = re.search(r'cbuffer\s+\w*SceneConstantBuffer\s*:\s*register\(b(\d+),\s*space(\d+)\)\s*\{([^}]*)\}', code)
    if not block:
        return {}
    offset, locations = 0, {}
    for declaration in block[3].split(';'):
        field = re.fullmatch(r'\s*((?:float|u?int)4|column_major\s+float4x4)\s+(\w+)(?:\[(\d+)\])?\s*', declaration)
        if not field:
            break
        locations[field[2]] = dict(cbv=int(block[1]), register_space=int(block[2]), offset_bytes=offset)
        offset += (64 if field[1].startswith('column_major') else 16) * int(field[3] or 1)
    return locations


def _space_depth(r, path, code, reads, info):
    constants = _scene_constants(code)
    sample = reads[0]
    component = re.escape(sample[1]) + r'\.x\b'
    if info['sample_type'] == 'uint':
        # A uint SRV containing quantized Z and classifications is not a
        # depth-compatible view. Keep its unpacking recipe out of DSV ranking.
        masked = component + r'\s*&\s*16777215\b'
        inline = masked + r'\)+'
        split = (r'int (_\d+) = ' + masked + r';\s*float (_\d+) = float\(\(uint\)\1\);\s*'
                 r'float _\d+ = \2')
        normalized = re.compile('(?:' + inline + '|' + split + r')\s*\*\s*5\.960465188081798e-08f\b').search(code, sample.end())
        if normalized:
            info.update(encoding='packed-unorm24', channels='x', decode='(x & 0xffffff) / 16777215',
                        decode_line=r.line(path, normalized))
            high = re.compile(component + r'\)+\s*>>\s*24\b').search(code, sample.end())
            if high:
                info['upper_byte_line'] = r.line(path, high)
        return
    if info['sample_type'] not in ('float', 'float4'):
        return
    # Follow the sampled scalar into the actual inverse projection or
    # near/Z division. A comparison with the clear value alone is ambiguous.
    for sample in reads:
        component = re.escape(sample[1]) + r'\.x\b'
        start = sample.end()
        selected = re.compile(r'\b(_\d+)\s*=\s*' + component + r'\s*;').search(code, start)
        operand = component
        if selected:
            operand = '(?:' + component + '|' + selected[1] + r'\b)'
        clamp = r'max\(1\.0000000116860974e-07f,\s*' + operand + r'\)'
        z = re.compile(r'\bfloat\s+(_\d+)\s*=\s*' + clamp).search(code, start)
        value = '(?:' + clamp + '|' + z[1] + r'\b)' if z else clamp
        near = re.compile(r'_nearFarProj\.x\s*/\s*' + value).search(code, start)
        matrix = re.compile(r'mad\(\((_invViewProj(?:Relative)?)\[3\]\.z\),\s*' + value + ',').search(code, start)
        if near and '_nearFarProj' not in constants:
            near = None
        if matrix and matrix[1] not in constants:
            matrix = None
        if near or matrix:
            info.update(channels='x', encoding='device-z')
            if selected and z and z[0].endswith(selected[1] + ')'):
                info.update(conditional=True, selection_line=r.line(path, selected),
                            scope='The shader can substitute another depth plane before reconstruction.')
                stencil = re.search(r'g_stencil\s*:\s*register\(t(\d+),\s*space(\d+)\)', code)
                opaque = re.search(r'g_depthOpaque\s*:\s*register\(t(\d+),\s*space(\d+)\)', code)
                switch = re.search(r'uint2 (_\d+) = \w*g_stencil\.Load\([^;]+;\s*int (_\d+) = \1\.x & 127;'
                                   r'[\s\S]*?bool (_\d+) = \(\2 == 24\);\s*\[branch\]\s*if \(\3\)\s*\{\s*'
                                   r'uint _\d+ = \w*g_depthOpaque\.Load', code)
                if stencil and opaque and switch:
                    info['alternate'] = dict(stencil_srv=int(stencil[1]), stencil_space=int(stencil[2]),
                                             stencil_channel='x', when='(stencil.x & 127) == 24', srv=int(opaque[1]),
                                             register_space=int(opaque[2]), selection_line=r.line(path, switch))
            if near:
                info.update(reversed_z=True, linearize='near / max(1e-7, z)', near_line=r.line(path, near))
                info['near_x'] = constants['_nearFarProj']
            if matrix:
                info['inverse_projection'] = dict(constants[matrix[1]], symbol=matrix[1], major='column',
                                                  use_line=r.line(path, matrix))
        elif not info.get('encoding') and re.compile(component + r'\s*<\s*1\.0000000116860974e-07f').search(code, start):
            info.update(channels='x', usage='background-test', scope='The threshold does not establish depth units.')


def _space_motion(r, path, code, sample, info):
    source = re.escape(sample[1])
    tail = code[sample.end():]
    if re.search(source + r'\.x\s*\*\s*_motionBlurParam\.x', tail):
        info.update(usage='motion-blur', channels='x', scope='Blur strength does not establish temporal displacement.')
        if re.search(r'(_\d+) = _textureSizeAndInvSize\.y / _textureSizeAndInvSize\.x;\s*'
                     r'float (_\d+) = \1 \* _motionBlurParam\.x;\s*float _\d+ = \2 \* ' + source + r'\.y;', tail):
            info.update(channels='xy', aspect_correction='height / width')
        return
    scale = re.match(r'\s*(_\d+)\s*=\s*\(' + source + r'\.x \* 2\.0f\);\s*'
                     r'(_\d+)\s*=\s*\(' + source + r'\.y \* 2\.0f\);\s*\}\s*else\s*\{', tail)
    if not scale:
        return
    dx, dy = scale.groups()
    static = tail[scale.end():].partition('}')[0]
    if not all(re.search(dst + rf' = [^;]*_projToPrevProj\[{axis}\]\.z[^;]* / _\d+\) - _\d+\);', static)
               for axis, dst in enumerate((dx, dy))):
        return
    if not (re.search(r'\(' + dx + r' \* 0\.5f\) \+ _\d+', tail) and
            re.search(r'_\d+ - \(' + dy + r' \* 0\.5f\)', tail)):
        return
    locations = _scene_constants(code)
    info.update(usage='conditional-motion', channels='xy', ndc_previous_minus_current='2 * sample.xy',
                uv_displacement=['x', '-y'], pixel_scale=['width', '-height'],
                static_branch='project current clip into previous clip')
    if '_projToPrevProj' in locations:
        info['clip_to_previous'] = dict(locations['_projToPrevProj'], major='column')
    if '_bufferSizeAndInvSize' in locations and '_bufferSizeAndInvSize.x' in tail and '_bufferSizeAndInvSize.y' in tail:
        info['buffer_size_xy'] = locations['_bufferSizeAndInvSize']
    stencil = re.search(r'g_stencil\s*:\s*register\(t(\d+),\s*space(\d+)\)', code)
    packed = re.search(r'g_depthOpaque\s*:\s*register\(t(\d+),\s*space(\d+)\)', code)
    if stencil and re.search(r'g_stencil\.Load\(', code):
        info['selector'] = dict(srv=int(stencil[1]), register_space=int(stencil[2]), channel='x')
    elif packed and re.search(r'g_depthOpaque\.Load\([^;]+;\s*int _\d+ = [^;]+>> 24;', code):
        info['selector'] = dict(srv=int(packed[1]), register_space=int(packed[2]), channel='x', shift_right=24)
    if 'selector' in info:
        info.update(usage='stencil-selected-motion', coverage='dynamic-objects',
                    scope='The stencil selects the source. A zero vector is not an empty-pixel marker.')
    # Only the replacement's optional denoiser adds this term. It does not
    # describe jitter embedded in the original object's velocity texture.
    delta = re.search(r'if \(RT_QUALITY >= 1\.f\)\s*\{\s*'
                      r'_rndx_jitter_delta_u = \(_temporalAAJitter\.x - _temporalAAJitter\.z\) \* 0\.5f;\s*'
                      r'_rndx_jitter_delta_v = \(_temporalAAJitter\.y - _temporalAAJitter\.w\) \* 0\.5f;', code)
    if delta and '_temporalAAJitter' in locations:
        info['replacement_jitter'] = dict(locations['_temporalAAJitter'], condition='RT_QUALITY >= 1',
                                          uv_delta='(xy - zw) / 2', line=r.line(path, delta))


def _space_color(r, path, code, info):
    # Typed loads alone do not identify a presentation image or a HUD-free
    # resource. Keep the actual consumer outputs attached to the read site.
    info['scope'] = 'Scene-color input to this effect. Output identity and HUD coverage are separate observations.'
    targets = sorted({int(slot or 0) for slot in re.findall(r':\s*SV_Target(\d*)\b', code)})
    if targets:
        info['rtvs'] = targets
    writes = []
    for m in re.finditer(r'RWTexture2D<(\w+)>\s+(\w+)\s*:\s*register\(u(\d+),\s*space(\d+)\)', code):
        store = re.search(r'\b' + re.escape(m[2]) + r'\[[^;\n]+\]\s*=(?!=)', code)
        if store:
            writes.append(dict(uav=int(m[3]), register_space=int(m[4]), symbol=m[2],
                               store_type=m[1], write_line=r.line(path, store)))
    if writes:
        info['texture_writes'] = writes
    if 'pq::DecodeSafe(color_pq' in code and 'pq::EncodeSafe(color_bt2020' in code:
        info['replacement_processing'] = 'PQ BT.2020 decode and re-encode'
    elif 'srgb::Decode(color_bt709)' in code and 'srgb::Encode(color_bt709)' in code:
        info['replacement_processing'] = 'sRGB BT.709 decode and re-encode'
    elif 'ConvertAP1ToBT709(' in code and 'EncodeLutInputPQ(' in code and 'CustomTonemap(' in code:
        info['replacement_processing'] = 'Tone mapping with an AP1 to BT.709 lookup path'


def _space_texture(r, path, code, declaration, role):
    name = declaration[1]
    info = dict(register_space=int(declaration[3]), srv=int(declaration[2]), symbol=name)
    typed = re.match(r'Texture2D<(float[234]?|uint)>\s', declaration[0].lstrip())
    reads = list(re.finditer(r'\b(?:float[234]?|uint)\s+(_\d+)\s*=\s*' + re.escape(name)
                             + r'\.(Load|SampleLevel|Sample)\(([^;\n]+)\)\s*;', code))
    if typed and reads:
        first = reads[0]
        args = first[3]
        if 'SV_DispatchThreadID' in args:
            coordinates = 'dispatch-texel'
        elif 'SV_GroupThreadID' in args:
            coordinates = 'tiled-texel'
        elif first[2] == 'Load':
            coordinates = 'integer-texel'
            pixel = re.match(r'int3\((_\d+),\s*(_\d+),\s*0\)', args)
            if pixel and all(re.search(r'\b' + var + r'\s*=\s*u?int\(SV_Position\.' + axis + r'\)', code)
                             for var, axis in zip(pixel.groups(), 'xy')):
                coordinates = 'sv-position-texel'
        elif 'float2(TEXCOORD.x, TEXCOORD.y)' in args:
            coordinates = 'texcoord-uv'
        else:
            coordinates = 'computed-uv'
        info.update(space_evidence_version=SPACE_EVIDENCE_VERSION, sample_type=typed[1],
                    access=sorted({m[2] for m in reads}), first_sample_line=r.line(path, first),
                    first_coordinates=coordinates)
        if role == 'depth':
            _space_depth(r, path, code, reads, info)
            if info.get('encoding') == 'device-z':
                # Older clients read shader.srv from space zero even if an
                # extra word is present. A distinct method stays inert there.
                return r.field(role, path, declaration, 'srv', 'binding', 91, method='shader.srv.space',
                               words=[info['srv'], info['register_space']], format=0, detail=info)
        elif role == 'motion' and typed[1] == 'float2':
            _space_motion(r, path, code, first, info)
        elif role == 'color':
            _space_color(r, path, code, info)
    return r.field(role, path, declaration, 'Typed texture in a nonzero descriptor space', 'binding', 91, detail=info)


def reno_inputs(r, path, code, dependencies=None):
    fields = []
    for m in TEXTURE.finditer(code):
        name = m[1]
        simple = name.rsplit('__', 1)[-1].removeprefix('g_').lower().replace('_', '')
        role = ROLES.get(simple)
        if simple == 'inputtexture' and 'taa_' in path.lower():
            role = 'color'
        if simple.startswith('pdefaultmaterial') and simple.endswith('depthbuffertexturetexture'):
            role = 'depth'
        if not role or not re.search(rf'\b{re.escape(name)}\s*(?:\.|\[)', code[m.end():]):
            continue
        if m[3] and int(m[3]):
            fields.append(_space_texture(r, path, code, m, role))
            continue
        exact = simple in ('scenedepthtexture', 'scenetexturesstructscenedepthtexture', 'scenecolortexture',
                           'motionvectorstexture', 'scenecolorpreviousframetexture', 'scenevelocitysampler',
                           'readonlydepth', 'smpldepthtex', 'smplprevscenetex', 'smplscenetex', 'motionvector')
        detail = {'symbol': name}
        if simple == 'lineardepthsampler':
            detail['encoding'] = 'linear'
            headers = _focus_depth(r, path, code, name, detail)
            if dependencies is not None and headers:
                dependencies.extend(headers)
        if simple == 'tmapdepthinx':
            detail['channels'] = 'x'
        fields.append(r.slot(role, path, m, m[2], score=96 if exact or 'taa_' in path.lower() else 88, **detail))
    if not fields:
        return []
    if 'VelocityTexture.SampleLevel' in code and 'viewportJitter' in code:
        translation = re.search(r'=\s*-(\w+\.xy) \* screenSize\.xy \+ v0\.xy;', code)
        if translation:
            fields.append(r.field('motion', path, translation, 'Current minus previous UV, scaled by screen size',
                                  detail={'scale': ['-width', '-height']}))
    if 'MotionVectorsTexture.SampleLevel' in code and '-0.498039216' in code:
        nonlinear = ('4.83004713', '1.41502368', '0.334370166', '0.100000001',
                     'r0.xy = v1.xy + r2.xy', 'MotionVectorsHistoryTexture.SampleLevel')
        if all(token in code for token in nonlinear):
            fields.append(r.field('motion', path, '-0.498039216',
                                  'Decode signed quartic motion near zero and linear tails, then add the UV displacement',
                                  detail={'center': '127/255', 'breakpoint': 0.334370166,
                                          'inner_multiplier': 2, 'inner_exponent': 4, 'outer_slope': 4.83004713,
                                          'outer_intercept_magnitude': 1.41502368, 'uv_scale': 0.1}))
        else:
            fields.append(r.field('motion', path, '-0.498039216', 'Recheck nonlinear velocity decoding',
                                  'blocked', 80, detail={'center': '127/255'}))
    if 'MotionVector.SampleLevel' in code and '-0.497999996' in code:
        fields.append(r.field('motion', path, '-0.497999996', 'Packed XY with a 0.498 bias in the blur shader',
                              'hint', 78, detail={'requires': 'scale and sign evidence for temporal use'}))
    for block in re.finditer(r'cbuffer\s+\w+\s*:\s*register\(b(\d+)\)\s*\{([^}]+)\}', code):
        jitter = re.compile(r'\bfloat2\s+viewportJitter\s*:\s*packoffset\(c(\d+)\.([xyzw])\)')
        for m in jitter.finditer(code, block.start(), block.end()):
            if 'viewportJitter.xy * invscreenSize.xy' in code:
                offset = int(m[1]) * 16 + 'xyzw'.index(m[2]) * 4
                fields.append(r.field('jitter', path, m, 'Viewport offset in pixels, verify the reconstruction sign',
                                      'binding', 90, detail={'cbv': int(block[1]), 'offset_bytes': offset}))
    return fields


def renodx(r):
    hashes = 'src/utils/shader.hpp'
    r.find(hashes, r'ComputeCRC32\(\s*static_cast<const uint8_t\*>\(desc->code\),\s*desc->code_size')
    matched = set()
    for path in r.src.files:
        parsed = REPLACEMENT.match(path)
        if not parsed:
            continue
        folder, _, crc, stage, major, minor = parsed.groups()
        paths = [hashes]
        code = _shader_code(r.src.text(path))
        fields = reno_inputs(r, path, code, paths)
        if not fields:
            continue
        addon = f'src/games/{folder}/addon.cpp'
        if addon in r.src.files:
            paths.append(addon)
        source = r.read(addon) if addon in paths else ''
        api = None
        if (int(major), int(minor)) >= (5, 1):
            api = 'dx12'
        elif re.search(r'\bDX11 Only\b', source, re.I):
            api = 'dx11'
        elif folder == 'alienisolation':
            guide = 'src/games/alienisolation/aliasisolation/TAA_IMPLEMENTATION.md'
            if guide in r.src.files and 'D3D11' in r.read(guide):
                paths.append(guide)
                api = 'dx11'
        game = reno_title(folder, source, path)
        name = PurePosixPath(path).name.lower()
        effect = 'taa' if re.search(r'\btaa_|temporal_?aa', name) else 'scene-read'
        tag = f'{folder}-{stage}-{crc}'.lower()
        if tag in matched:
            continue
        matched.add(tag)
        yield r.entry(tag, api, 'Original game shader CRC and a typed input sampled by its RenoDX replacement.',
                      shader(stage, effect, identity(crc, 'crc32'), shader_model=f'{major}.{minor}'),
                      fields, *paths, game=game, engine=None)
    base = 'src/games/alienisolation/aliasisolation/'
    addon, tracker = base + 'aliasisolation.hpp', base + 'runtime/taa.hpp'
    if addon in r.src.files:
        crc = r.find(addon, r'CAMERA_MOTION_PS = 0x([0-9A-Fa-f]{8})u')
        r.find(addon, r'is_camera_motion_ps = pixel_hash == shader_hashes::CAMERA_MOTION_PS')
        jitter = base + 'runtime/jitter.hpp'
        constants = base + 'runtime/constant_buffers.hpp'
        fields = [r.slot('depth', tracker, 'depth_srv = command_data.pixel_srv_t8', 8),
                  r.slot('motion', addon, r'CaptureCameraMotion\(cmd_list, \*data, CurrentRenderTarget0', 0, kind='rtv'),
                  r.field('jitter', constants, r'frame_state.taa_sample_index \* 7u\) % 16u',
                          'Alias Isolation uses a permuted Hammersley sequence only when its TAA runs',
                          detail={'samples': 16, 'stride': 7, 'seed': 238308531, 'units': 'projection'})]
        r.find(jitter, 'is_camera_motion_ps && data.pixel_cb_b2')
        r.find(jitter, r'MotionBlurPrevViewProjection = Identity\(\)')
        block = r.find(jitter, r'struct CbDefaultPSC\s*\{([^}]+)\}')[1]
        if re.fullmatch(r'(?:\s*Matrix4\s+\w+;)+\s*', block):
            matrices = re.findall(r'Matrix4\s+(\w+);', block)
            for name, value, changed in [('MotionBlurCurrInvViewProjection', 'inverse-vp', 'precomposed'),
                                         ('MotionBlurPrevViewProjection', 'vp-prev', 'identity')]:
                fields.append(r.field('camera', jitter, 'Matrix4 ' + name + ';', value, 'binding', 90,
                                      method='shader.cbv', words=[2, 64 * matrices.index(name)],
                                      detail={'storage': 'column-major', 'when_patched': changed}))
        yield r.entry('alien-isolation-camera-motion', 'dx11', 'Capture the live velocity target and matching scene depth at the camera-motion draw.',
                      shader('ps', 'camera-motion', identity(crc[1], 'crc32')), fields, hashes, base + 'TAA_IMPLEMENTATION.md',
                      game=('alien-isolation', 'Alien: Isolation'), engine=None)


UNRELATED = {
    'Game-Manager': ('src-tauri/src/game_launcher.rs', 'The launcher starts games and manages files outside their frame submission.'),
    'ShaderDeck': ('src/shaderdeck/installer.py', 'The installer deploys shader mods without reading their render passes.'),
    'SessionScope': ('linux-layer/src/frames.cpp', 'Frame timing and session telemetry contain no scene images or bound temporal inputs.'),
    'TSC2NoReload': (MAIN, 'The gameplay change affects ammunition and does not read the renderer.'),
}


def extract(src):
    """Return pass-specific facts and explicit non-applicability, without running add-on code."""
    reader = Reader(src)
    if reader.repo in UNRELATED:
        path, reason = UNRELATED[reader.repo]
        return [reader.entry('not-applicable', None, reason, {}, [], path, 'README.md', engine=None)]
    if reader.repo == 'renodx':
        return list(renodx(reader))
    if not reader.repo.endswith('DLSS'):
        return list(tweaks(reader))
    if reader.family in ('The-Quarry---', 'DarkPictures'):
        return list(quarry(reader))
    if reader.family == 'StageTour':
        return list(stage_tour(reader))
    fnv(reader)
    if reader.family in ('Digimon', 'DyingLight'):
        return list(digimon(reader) if reader.family == 'Digimon' else dying_light(reader))
    if reader.family == 'DeadIsland2':
        return [*dead_island(reader), *ue_layers(reader)]
    if reader.family in ('Reunion', 'DoubleExposure', 'Nobody'):
        return [*tsr(reader), *ue_layers(reader)]
    entries = []
    if reader.family in ('Stray', 'Visage'):
        entries.extend(ue4_dx11(reader))
    if reader.family in ('Stray', 'TrueColors', 'Callisto'):
        entries.extend(ue4_dx12(reader))
        entries.extend(ue_layers(reader))
    if not entries:
        raise ValueError(f'{src.project}: review unclassified renderer')
    return entries
