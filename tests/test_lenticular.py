"""The lenticular cloud's object, particle system and texture (tools/make_lenticular.py,
xp_gliding/assets/wave/). Where it goes is tested in test_wave_terrain.py and test_plugin_smoke.py."""

import sys
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from tests.test_styles import pss_blocks, table_rows
from xp_gliding.adapter import lenticular

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "xp_gliding" / "assets" / "wave"


@pytest.fixture(scope="module")
def gen():
    sys.path.insert(0, str(REPO / "tools"))
    try:
        import make_lenticular
        yield make_lenticular
    finally:
        sys.path.remove(str(REPO / "tools"))


def test_the_shipped_files_are_what_the_generator_writes(gen):
    for path, payload in gen.outputs().items():
        bundled = gen.ASSETS / path
        if path.suffix == ".png":
            # Pillow can use different zlib builds for the same picture: compare the pixels.
            with Image.open(bundled) as actual, Image.open(BytesIO(payload)) as expected:
                assert actual.format == expected.format == "PNG"
                assert actual.mode == expected.mode == "RGBA"
                assert actual.size == expected.size
                assert actual.tobytes() == expected.tobytes()
        else:
            assert bundled.read_bytes() == payload, path


def test_the_lens_stays_where_it_formed_and_lives_as_long_as_the_plugin_feeds_it_for():
    pss = (FOLDER / "lenticular.pss").read_text(encoding="ascii")
    obj = (FOLDER / "lenticular.obj").read_text(encoding="ascii")
    assert "PARTICLE_SYSTEM lenticular.pss" in obj and "TEXTURE lenticular.png" in pss
    emitters = pss_blocks(pss, "EMITTER", "END_EMITTER")
    assert [next(line.split()[1] for line in e if line.startswith("NAME ")) for e in emitters] == [
        line.split()[1] for line in obj.splitlines() if line.startswith("EMITTER ")]
    for part in pss_blocks(pss, "PARTICLE", "END_PARTICLE"):
        for curve in ("DRAG_CURVE", "GRAVITY_CURVE", "TURBULENCE"):
            assert all(row[1] == 0.0 for row in table_rows(part, curve))
    subs = pss_blocks(pss, "SUB_EMITTER", "END_SUB_EMITTER")
    for sub in subs:
        low, high = table_rows(sub, "TIME_TO_LIVE")[0][1:]
        assert (low + high) / 2 == pytest.approx(lenticular.TTL_S)
        assert table_rows(sub, "INITIAL_SPEED")[0][1:] == [0.0, 0.0]
        # Turned at random all the way round, so nothing in a puff turns with the head in VR.
        assert table_rows(sub, "INITIAL_ROTATION")[0][1:] == [-180.0, 180.0]
        # The plugin's fill rate is within the rate table.
        assert table_rows(sub, "EMIT_RATE")[-1][0] >= lenticular.FILL_RATE


def test_the_shaded_base_is_drawn_last_thickest_last(gen):
    """X-Plane draws particle types in the order of the .pss, so the last cover the first."""
    layers = gen.lens()
    half = len(layers) // 2
    top, base = layers[:half], layers[half:]
    assert all(layer.tint == (1.0, 1.0, 1.0) or min(layer.tint) > 0.95 for layer in top)
    assert all(max(layer.tint) < 1.0 for layer in base)
    alphas = [layer.alpha for layer in base]
    assert alphas == sorted(alphas)
    assert min(base[-1].tint) == pytest.approx(min(gen.BASE_TINT), abs=0.02)
    assert np.mean([layer.box[2] for layer in base]) < np.mean([layer.box[2] for layer in top])


def test_the_texture_is_white_with_no_light_or_shade_of_its_own():
    with Image.open(FOLDER / "lenticular.png") as image:
        pixels = np.asarray(image.convert("RGBA"))
    assert (pixels[..., :3] == 255).all()
    alpha = pixels[..., 3].astype(float)
    # Round: no vertical gradient that would turn with the head in VR.
    assert np.abs(alpha - alpha[::-1, :]).max() <= 1 and np.abs(alpha - alpha.T).max() <= 1
