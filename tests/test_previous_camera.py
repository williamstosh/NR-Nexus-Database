"""Previous projections are evidence for a pair, never a current camera."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from project_research import binding, grade, programs, reading_choices
from research_readers import supported


def camera(value, words, score=96, **detail):
    return dict(kind="binding", field="camera", method="shader.cbv", value=value, words=words,
                detail=detail, research_confidence={"score": score})


def readings(*fields):
    row = dict(api="dx11", fields=fields, match=dict(stage="ps", shader=dict(algorithm="crc32", hash="12345678")))
    candidates = []
    for index, item in enumerate(fields):
        reader, recipe = binding(item, row)
        match = next(programs(row, item))
        if supported("dx11", match, reader):
            links = [index] if recipe is None else sorted([index, recipe])
            candidates.append((reader, grade(row, item, match, reader), links))
    return list(reading_choices(candidates))


class PreviousCamera(unittest.TestCase):
    def test_ray_contains_the_same_previous_rows(self):
        previous = camera("vp-prev", [3, 480], order="row-major", rows="xyw")
        ray = camera("view-ray-prev-xyw", [3, 432, 480, 1, 0], order="row-major", rows="xyw")
        (reader, score, links, disputed), = readings(previous, ray)
        self.assertEqual((reader["value"], reader["words"]), (ray["value"], ray["words"]))
        self.assertEqual((score, links, disputed), (96, [0, 1], False))
        self.assertEqual(readings(previous), [])
        self.assertEqual(readings(previous | {"words": [3, 496]}, ray)[0][2], [1])

    def test_relative_origin_with_contiguous_xyw(self):
        current = camera("inverse-vp-origin", [0, 16, 80], order="row-major", space="camera-relative")
        previous = camera("vp-prev-xyw", [0, 96], order="row-major", rows="xyw")
        (reader, score, links, disputed), = readings(current, previous)
        self.assertEqual((reader["value"], reader["words"]), ("inverse-vp-origin-xyw", [0, 16, 80, 96]))
        self.assertEqual((score, links, disputed), (96, [0, 1], False))
        for other in ([], [previous | {"words": [1, 96]}],
                      [previous | {"research_confidence": {"score": 90}}],
                      [previous | {"detail": previous["detail"] | {"stage": "cs"}}]):
            (reader, score, links, _), = readings(current, *other)
            self.assertEqual((reader["value"], score, links), ("inverse-vp-origin", 96, [0]))

    def test_precomposed_pair_keeps_its_learning_grade(self):
        current = camera("inverse-vp", [2, 192], 90, storage="column-major", when_patched="precomposed")
        previous = camera("vp-prev", [2, 256], 90, storage="column-major", when_patched="identity")
        (reader, score, links, disputed), = readings(previous, current)
        self.assertEqual((reader["value"], reader["words"]), ("inverse-vp-prev", [2, 192, 256]))
        self.assertEqual((score, links, disputed), (90, [0, 1], False))
        stronger = previous | {"research_confidence": {"score": 96}}
        self.assertEqual(readings(current, stronger)[0][1], 90)
        self.assertFalse(supported("dx12", dict(scope="shader", stage="ps", shader_markers=["x"]), reader))
        self.assertEqual(readings(camera("vp-prev", [7, 128], order="row-major")), [])
