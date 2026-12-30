"""Synthetic factual anchors, independent of source or game binaries."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import catalog as db
import community_prism3d as p
import research

class Source:
    project=p.PROJECT
    def __init__(self):
        self.files={
          "LICENSE.md":"PolyForm Noncommercial License 1.0.0",
          "README.md":"227300 = ETS2, 270880 = ATS",
          "docs/DEVELOPMENT.md":"Prism3D engine, DirectX 11.1",
          "src/game_taa.h":"""ATS flat 3840x2160
          b[4 + 4 * i]
          kResolvePs[4] = {0x6b3e199e, 0xb5bb6baa, 0xb1149c64, 0x608b8a38}
          kCompressPs[4] = {0xa7d091c8, 0x9f069c86, 0x2f1d45b6, 0x973271c1}
          jx = cb[32], jy = cb[33], tw = cb[44], th = cb[45]
          """,
          "src/inject.cpp":"""ChecksumIs(code, len, GameTaa::kCompressPs)
          ChecksumIs(code, len, GameTaa::kResolvePs)
          amtrucks.exe
          void TaaOnCompress(
          PSGetShaderResources(0, 1, &v)
          d.Format != DXGI_FORMAT_R16G16B16A16_FLOAT
          void TaaOnResolve(
          OMGetRenderTargets(2, rtv, nullptr)
          PSGetConstantBuffers1(0, 1, &cb, &first, &num)
          off = first * 16u
          """,
          "docs/CAPTURE_FINDINGS.md":"""ETS2 1.61.1.1, flat, DX11
          3840x2160 window, scene renders at **2880x2160**
          Main G-buffer RT0..2 R16G16B16A16_FLOAT RT3 R16G16B16A16_UINT D32_FLOAT_S8X24_UINT
          Reversed-Z. Depth cleared to 0.0, GREATER.
          Scene depth has no SRV bind
          v4..v7 full MVP
          """,
          "src/motion_vectors.cpp":"""MVP_prev * inverse(MVP_cur)
          float lo = cabin ? 0.9 : 0.01;
          float hi = cabin ? 1.0 : 0.9;
          CandidateRecord::Record(
          """,
          "src/scene_dlaa.cpp":"""depthInverted=*/true
          sd.Format = DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS
          DXGI_FORMAT_R32G8X24_TYPELESS, D3D11_BIND_SHADER_RESOURCE
          """,
          "docs/DLAA_INTEGRATION.md":"Prism3D has no velocity buffer"
        }
    def text(self,path):return self.files[path]

class Prism3dTests(unittest.TestCase):
    def test_facts_and_reader_candidates(self):
        src=Source()
        color,resolve,guides=list(p.extract(src))
        self.assertEqual(color["match"]["shader"]["hash"],"9f069c86a7d091c8")
        self.assertEqual(resolve["match"]["shader"]["hash"],"b5bb6baa6b3e199e")
        self.assertEqual(color["fields"][0]["words"],[0])
        self.assertEqual(resolve["fields"][0]["words"],[0,176,180])
        self.assertEqual(resolve["fields"][1]["detail"]["byte_offsets"],[128,132])
        self.assertEqual(resolve["fields"][1]["kind"],"algorithm")
        self.assertEqual(resolve["fields"][1]["detail"]["nexus_sign"],"unverified")
        self.assertTrue(all(f["kind"]!="binding" for f in guides["fields"]))
        self.assertEqual([color["app_id"],guides["app_id"]],["270880","227300"])
        self.assertTrue(all(row["license"]==p.LICENSE for row in (color,resolve,guides)))
        self.assertTrue(all(f["score"]<95 for row in (color,resolve,guides) for f in row["fields"]))
        self.assertEqual(research.adapter(p.PROJECT),"community_prism3d")

    def test_moved_slot_or_changed_license_not_invented(self):
        src=Source()
        src.files["src/inject.cpp"]=src.files["src/inject.cpp"].replace("PSGetShaderResources(0","PSGetShaderResources(1")
        with self.assertRaises(db.Invalid):list(p.extract(src))
        src=Source();src.files["LICENSE.md"]="unknown"
        with self.assertRaises(db.Invalid):list(p.extract(src))

if __name__=="__main__":unittest.main()
