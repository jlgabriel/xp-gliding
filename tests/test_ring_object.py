"""The object for a whole sky, made from a cloud style's files."""
import glob
import os
import re

import pytest

from xp_gliding.adapter import ring_object as ro
from xp_gliding.engine.cloud_order import RINGS

CLOUDS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "xp_gliding", "assets", "clouds")
STYLES = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(CLOUDS, "*", "cumulus.obj")))


def style(name):
    out = []
    for file in ("cumulus.obj", "cumulus.pss"):
        with open(os.path.join(CLOUDS, name, file), encoding="utf-8") as f:
            out.append(f.read())
    return out


def blocks(kind, text):
    return re.findall(rf"(?ms)^{kind}\n.*?^END_{kind}\n", text)


def rates(emitter):
    """[(particle type, particles a second at a dataref of 1 by its table)] of an emitter."""
    kinds = [int(k) for k in re.findall(r"PARTICLE_TYPE (\d+)", emitter)]
    tables = re.findall(r"(?ms)^EMIT_RATE\n.*?^END_KEYFRAME", emitter)
    out = []
    for kind, table in zip(kinds, tables, strict=True):
        rows = [tuple(map(float, row.split())) for row in table.splitlines() if row.startswith("\t")]
        x, low, high = next(row for row in rows if row[0] >= 1.0)
        assert rows[0] == (0.0, 0.0, 0.0)
        out.append((kind, (low + high) / 2.0 / x))
    return out


@pytest.mark.parametrize("name", STYLES)
def test_the_looks_are_the_styles_in_every_ring_the_farthest_first(name):
    obj, pss = style(name)
    made = ro.convert(obj, pss, RINGS)
    types, emitters = blocks("PARTICLE", pss), blocks("EMITTER", pss)
    new_types, new_emitters = blocks("PARTICLE", made.pss), blocks("EMITTER", made.pss)
    assert len(new_types) == RINGS * len(types) and len(new_emitters) == RINGS * len(emitters)

    def plain(text):
        text = re.sub(r"(NAME) (?:r\d+_)?|MAX_PARTICLES \d+|PARTICLE_TYPE \d+|DREF .*rate.*", r"\1", text)
        return re.sub(r"(?ms)^EMIT_RATE\n.*?^END_KEYFRAME_TABLE\n", "", text)

    for place, ring in enumerate(reversed(range(RINGS))):
        some = slice(place * len(types), (place + 1) * len(types))
        assert list(map(plain, new_types[some])) == list(map(plain, types))
        assert all(f"NAME r{ring}_" in text for text in new_types[some])
        some = slice(place * len(emitters), (place + 1) * len(emitters))
        assert list(map(plain, new_emitters[some])) == list(map(plain, emitters))
        for old, new in zip(emitters, new_emitters[some], strict=True):
            assert f"DREF xp_gliding/clouds/rate_{ring}\n" in new and "DREF xp_gliding/clouds/rate\n" not in new
            assert "DREF xp_gliding/clouds/scale\n" in new
            assert [k for k, _ in rates(new)] == [k + place * len(types) for k, _ in rates(old)]
    # The object places each ring's emitters where the style's are, in the same order.
    placed = [line.split() for line in obj.splitlines() if line.startswith("EMITTER ")]
    new = [line.split() for line in made.obj.splitlines() if line.startswith("EMITTER ")]
    assert new == [["EMITTER", f"r{ring}_{line[1]}", *line[2:]] for ring in reversed(range(RINGS)) for line in placed]
    assert [x for x in made.obj.split("\n") if x and "EMITTER" not in x] == \
        [x for x in obj.split("\n") if x and "EMITTER" not in x]


@pytest.mark.parametrize("name", STYLES)
def test_a_visit_gives_the_steady_cloud_in_the_styles_proportions(name):
    """As X-Plane gives them out: one particle of each kind in the first frame, then rate x time."""
    obj, pss = style(name)
    made = ro.convert(obj, pss, RINGS)
    steady = dict(pair for emitter in blocks("EMITTER", pss) for pair in rates(emitter))
    new = dict(pair for emitter in blocks("EMITTER", made.pss)[:len(blocks("EMITTER", pss))] for pair in rates(emitter))
    assert made.kinds == len(steady) and made.steady == pytest.approx(sum(steady.values()))

    def visit(seconds, frame_s):
        told = made.k_for(seconds) / frame_s
        assert told < ro.TOP
        return {kind: 1.0 + new[kind] * told * frame_s for kind in steady}

    for frame_s in (1 / 200, 1 / 60, 1 / 20):
        for seconds in (20.0, 40.0, 60.0, 180.0):
            assert sum(visit(seconds, frame_s).values()) == pytest.approx(seconds * made.steady, rel=1e-4)
        assert visit(ro.BATCH_S, frame_s) == pytest.approx({k: r * ro.BATCH_S for k, r in steady.items()}, rel=1e-3)
        few = visit(20.0, frame_s)  # a far cloud's: near enough
        assert all(few[k] == pytest.approx(20.0 * r, abs=1.0) for k, r in steady.items())
    # The least a visit can give.
    assert made.k_for(made.least_s) == 0.0 == made.k_for(0.0)
    assert made.least_s * made.steady == pytest.approx(made.kinds)


def test_the_files_are_written_with_their_texture(tmp_path):
    path, made = ro.write(os.path.join(CLOUDS, "standard", "cumulus.obj"), str(tmp_path / "a" / "standard"), 3)
    folder = os.path.dirname(path)
    assert sorted(os.listdir(folder)) == ["sky.obj", "sky.png", "sky.pss"]
    with open(path, encoding="utf-8") as f:
        assert "PARTICLE_SYSTEM sky.pss\n" in f.read()
    with open(os.path.join(folder, "sky.pss"), encoding="utf-8") as f:
        text = f.read()
    assert " TEXTURE sky.png\n" in text and text == made.pss


@pytest.mark.parametrize("old, new, why", [
    ("DREF xp_gliding/clouds/rate\n", "DREF sim/time/paused\n", "does not read"),
    ("EMIT_RATE\nSLOT 0\n", "EMIT_RATE\n", "does not follow"),
    ("EMIT_RATE\nSLOT 0\n", "EMIT_RATE\nSLOT 1\n", "does not follow"),
    ("END_PARTICLE\n", "", "no particles"),
])
def test_a_style_that_cannot_be_fed_this_way_says_why(old, new, why):
    obj, pss = style("standard")
    assert old in pss
    with pytest.raises(ro.StyleError, match=why):
        ro.convert(obj, pss.replace(old, new), RINGS)


def test_a_style_with_geometry_is_not_drawn_this_way():
    obj, pss = style("standard")
    with pytest.raises(ro.StyleError, match="geometry"):
        ro.convert(obj + "TRIS 0 3\n", pss, RINGS)
    with pytest.raises(ro.StyleError, match="no emitter"):
        ro.convert(obj.replace("EMITTER ", "# "), pss, RINGS)
