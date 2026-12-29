"""Synthetic sources only. Real snapshots are replayed outside the test tree."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import community_danish as danish


class Source:
    def __init__(self, name, files):
        self.project = 'GreatDanish1026/' + name
        self.sources = files
        self.files = tuple(files)

    def text(self, name):
        return self.sources[name]


class DanishTests(unittest.TestCase):
    def test_linear_depth_uses_the_current_temporal_projection(self):
        # Exercise non-default offsets and a different texture slot.
        files = {
            danish.FINDINGS: '\n'.join([
                'cbuffer $Params (b0, 512 bytes)',
                '\x60TemporalAAPrevViewProj\x60 224',
                "\x60TemporalAADepthViewProj\x60 320 (= this frame's view-proj; becomes next frame's Prev)",
                't5 **linear depth** (r32f), t2 history rgba16f',
            ]),
            danish.HOST: '\n'.join([
                'constexpr uint32_t kTaaPs = 0x11223344;',
                'colorRes = ViewResource(ps.psSrv[0]); targetRes = ViewResource(ps.rtv0);',
                'srvs[2] = { ps.psSrv[5].handle, flags }; int first = ps.psCb0.offset / 16;',
                'SampleOffset(index, &sx, &sy);',
            ]),
            danish.MOTION: '\n'.join([
                'cbuffer Params : register(b0) { float4 PrevViewProj[4]; // 224: projection',
                'float depth = LinearDepth[id.xy];',
                'float3 position = wCameraPosition.xyz + ray * depth;',
                'MotionOut[id.xy] = dot(world, PrevColumn(3));',
            ]),
            danish.MAIN: '',
        }

        def extract():
            return next(danish.digimon(danish.Reader(Source('DigimonDLSS', files))))

        fields = {field['field']: field for field in extract()['fields']}
        self.assertEqual(fields['camera']['words'], [0, 320, 224])
        self.assertEqual(fields['depth']['words'], [5])
        self.assertEqual(fields['depth']['value'], 'srv.x.linear')
        files[danish.FINDINGS] = files[danish.FINDINGS].replace('320', '224')
        with self.assertRaisesRegex(ValueError, 'VP layout'):
            extract()

    def test_two_signatures_one_live_input(self):
        # The identifiers and registers are deliberately different from the games.
        source = Source('FallenOrderTweaks', {
            'src/addon.cpp': '\n'.join([
                'device_api::d3d11', '// DXBC container hash',
                '{' + ', '.join(f'0x{i:02x}' for i in range(16)) + '}, 1234, Feature::Gtao',
                '{' + ', '.join(f'0x{i:02x}' for i in range(16, 32)) + '}, 5678, Feature::Shadows',
            ]),
            'src/shaders/gtao.hlsl': 'Texture2D SceneDepth : register(t6);',
            'src/shaders/shadow.hlsl': 'Texture2D SceneDepth : register(t7);',
        })
        ao, shadow = danish.dxbc_depth(danish.Reader(source))
        self.assertEqual(ao['match']['shaders'], [{'algorithm': 'dxbc-digest64-le', 'hash': '0706050403020100'}])
        self.assertEqual(ao['fields'][0]['words'], [6])
        self.assertEqual(shadow['fields'][0]['words'], [7])
        self.assertEqual(shadow['fields'][0]['format'], 0)

    def test_root_cbv_offsets_are_bytes(self):
        reader = danish.Reader(Source('Example', {
            danish.HOST: '\n'.join(['ReadConstantsUpTo(cl, s.compute, 7, view.data(), 33);',
                                    'const int kViewClipToPrevClip = 720, kViewJitter = 800;',
                                    'const int kViewSize = 960, kViewRectMin = 912;'])}))
        fields = {f['field']: f for f in danish.ue4_view(reader)}
        self.assertEqual(fields['jitter']['value'], 'ndc+-')
        self.assertEqual(fields['camera']['words'], [7, 720])
        self.assertEqual(fields['dimensions']['words'], [7, 960, 912])
        self.assertEqual(fields['jitter']['method'], 'shader.root-cbv')
        self.assertEqual(fields['jitter']['line'], 2)

    def test_crc_bindings_and_license(self):
        shader = 'src/games/demo/taa_0xDE00CAFE.ps_6_0.hlsl'
        files = {
            'LICENSE': 'MIT License\nPermission is hereby granted',
            'src/utils/shader.hpp': 'ComputeCRC32(static_cast<const uint8_t*>(desc->code), desc->code_size);',
            'src/games/demo/addon.cpp': 'const char *DESCRIPTION = "RenoDX for Another Example";',
            shader: '\n'.join([
                '// SPDX-License-Identifier: BSD-2-Clause',
                '/* Texture2D MotionVector : register(t0);',
                '   return MotionVector.Load(z); */',
                'Texture2D<float> SceneDepthTexture : register(t12);',
                'Texture2D<float> DepthMap : register(t11);',
                'Texture2D<float2> VelocityTexture : register(t4, space2);',
                'Texture2D<float4> DepthFalloffRamp : register(t9);',
                'return SceneDepthTexture.Load(z) + VelocityTexture.Load(z).x + DepthFalloffRamp.Load(z).x;',
            ]),
        }
        row, = danish.extract(Source('renodx', files))
        self.assertEqual(row['license'], 'MIT')
        self.assertEqual(row['licenses'][shader], 'BSD-2-Clause')
        self.assertEqual(row['match']['shader'], {'algorithm': 'crc32', 'hash': 'de00cafe'})
        self.assertEqual(row['api'], 'dx12')
        self.assertEqual(row['game_id'], 'another-example')
        depth, motion = row['fields']
        self.assertEqual((depth['field'], depth['words'], depth['line']), ('depth', [12], 4))
        self.assertEqual(motion['detail']['register_space'], 2)
        self.assertNotIn('method', motion)
        del files[shader]
        files[shader.replace('6_0', '5_0')] = 'Texture2D DepthMap : register(t1);\nreturn DepthMap.Load(z);'
        row, = danish.extract(Source('renodx', files))
        self.assertIsNone(row['api'])

    def test_placeholders_cannot_identify_a_shader(self):
        for value in ('dead0004', 'fffffff8', '00000000'):
            reader = danish.Reader(Source('Example', {danish.COMMON: f'constexpr uint32_t kResolve = 0x{value};'}))
            with self.assertRaisesRegex(ValueError, 'inactive shader'):
                reader.key('kResolve')

    def test_controls_are_not_bindings(self):
        fake = Source('TrueColorsTweaks', {danish.MAIN: 'test(L"r.TemporalAASamples", L"4")', 'README.md': 'Fixture'})
        row, = danish.extract(fake)
        self.assertEqual(row['license'], 'NOASSERTION')
        self.assertEqual(row['fields'][0]['kind'], 'hint')
        self.assertLess(row['fields'][0]['score'], 95)
        self.assertNotIn('shader', row['match'])

    def test_object_decode_follows_selected_mode(self):
        velocity = '\n'.join(['encoded.x > 0', '32767.0 / 65535.0', '0.499 * 0.5',
                              'if (ObjectMode == 1) x = sign(v) * v * v * 0.5;',
                              'Motion[id] = -v * float2(0.5 * Size.x, -0.5 * Size.y);'])
        for mode, expected in [(0, 'linear'), (1, 'signed-square-half')]:
            source = Source('Example', {danish.MOTION: velocity, danish.HOST: f'int objectMode = {mode};'})
            row = danish.ue_motion(danish.Reader(source))
            self.assertEqual(row['kind'], 'algorithm')
            self.assertEqual(row['detail']['post_decode'], expected)

    def test_quarry_registers_come_from_the_current_dispatch(self):
        source = Source('The-Quarry---DLSS', {
            danish.PROBE: '\n'.join([
                'memcpy(&k, p + 4, 8);', 'g_api != device_api::d3d12 || !IsTaau(st.cs)',
                'kTaauShaders[] = {0x1234432111223344ull};', 'bool IsTaau()',
                'color = ResolveTableSlot(dev, st, true, Slot::srv, 7)',
                'depth = ResolveTableSlot(dev, st, true, Slot::srv, 6)',
                'velocity = ResolveTableSlot(dev, st, true, Slot::srv, 3)',
                'output = ResolveTableSlot(dev, st, true, Slot::uav, 2)',
                'f.renderW = static_cast<uint32_t>(row(cb0, 13)[0]);',
                'f.outW = static_cast<uint32_t>(row(cb0, 24)[2]);',
                'f.jitterX = row(cb0, 9)[0];', 'memcpy(f.clipToPrevClip, row(cb1, 7), 64);',
                'memcpy(&cameraCut, row(cb0, 3) + 1, 4);', 'f.reset = DetectCameraCut();']),
            danish.FINDINGS: 't5 | synthetic history',
            danish.PREPARE: '\n'.join(['encoded.x > 0', '32767.0 / 65535.0', '0.499 * 0.5',
                                       'return -velocity * float2(0.5, -0.5) * ViewSize;',
                                       'const bool stale = false;', 'OutMotion[id] = v;']),
        })
        row, = danish.quarry(danish.Reader(source))
        reads = {f['field']: f['words'] for f in row['fields'] if 'method' in f}
        self.assertEqual(reads['color'], [7])
        self.assertEqual(reads['depth'], [6])
        self.assertEqual(reads['pass'], [2])
        self.assertEqual(reads['jitter'], [0, 144])
        self.assertEqual(reads['dimensions'], [0, 208])
        self.assertEqual(reads['camera'], [1, 112])
        self.assertEqual(reads['reset'], [0, 52])


if __name__ == '__main__':
    unittest.main()
