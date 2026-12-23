import cv2
import numpy as np
import pytest

from slipring.blink import H, W, Blink
from slipring.state import Kind, Shot

HEAD = 1100  # the person sits right of centre


@pytest.fixture(scope="module")
def fx():
    effect = Blink()
    yield effect
    effect.close()


@pytest.fixture(scope="module")
def room():
    x, y = np.meshgrid(np.linspace(20, 120, W), np.linspace(0, 60, H))
    return np.stack([x, y + 30, 140 - x], -1).astype(np.uint8)


@pytest.fixture(scope="module")
def matte():
    """A head and shoulders reaching the bottom edge, at the outline's 960x540."""
    y, x = np.mgrid[:H // 2, :W // 2] * 2
    head = ((x - HEAD) / 110) ** 2 + ((y - 330) / 150) ** 2 < 1
    body = ((x - HEAD) / 330) ** 2 + ((y - 1000) / 520) ** 2 < 1
    return (head | body).astype(np.float32)


@pytest.fixture(scope="module")
def live(room):
    return np.random.default_rng(0).integers(0, 256, room.shape, np.uint8)


def body(matte):
    """Output pixels inside the outline, less the 2 pixels where a hard edge blends when enlarged."""
    return cv2.erode((matte > 0.9).astype(np.uint8), np.ones((3, 3))).repeat(2, 0).repeat(2, 1) > 0


@pytest.mark.parametrize("shot", [Shot(Kind.ROOM), Shot(Kind.SHUDDER, 0), *(Shot(Kind.BLINK, i) for i in (1, 2, 3))])
def test_live_refused_when_not_needed(fx, room, live, matte, shot):
    with pytest.raises(ValueError):
        fx.render(shot, room, live, matte)


@pytest.mark.parametrize("shot", [Shot(Kind.LIVE), Shot(Kind.FADE, 2), Shot(Kind.BLINK, 0)])
def test_live_required_when_needed(fx, room, matte, shot):
    with pytest.raises(ValueError):
        fx.render(shot, room, None, matte)


def test_live_and_room_pass_through_untouched(fx, room, live):
    assert (fx.render(Shot(Kind.LIVE), room, live) == live).all()
    assert (fx.render(Shot(Kind.ROOM), room) == room).all()


def test_body_step_keeps_the_background_and_brightens_the_person(fx, room, matte):
    grey = np.full_like(room, 90)
    out = fx.render(Shot(Kind.BLINK, 0), room, grey, matte)
    assert abs(out[:200, :300].astype(int) - 90).max() <= 1
    assert out[900, HEAD].min() > 130


def test_silhouette_hides_all_body_detail(fx, room, matte):
    out = fx.render(Shot(Kind.BLINK, 1), room, None, matte)
    assert out[body(matte)].min() >= 235


def test_soft_outline_still_hides_the_body(fx, room, matte):
    out = fx.render(Shot(Kind.BLINK, 1), room, None, matte * 0.91)
    assert out[body(matte)].min() >= 235


def test_pinch_has_no_flat_bottom_edge(fx, room, matte):
    out = fx.render(Shot(Kind.BLINK, 2), room, None, matte)
    assert out[-1, HEAD].min() >= 235
    white = (out.min(2) >= 235)
    assert 0 < white.sum() < 0.6 * (matte > 0.5).sum() * 4                    # clearly narrower
    assert abs(np.where(white[-1])[0].mean() - HEAD) < 20                     # pinched towards the head


def test_glint_is_room_plus_star_only(fx, room, matte):
    out = fx.render(Shot(Kind.BLINK, 3), room, None, matte).astype(int)
    y, x = np.mgrid[:H, :W]
    diff = abs(out - room).max(2)
    top = 180
    centre = (HEAD, top + (H - top) * 0.42)
    assert diff[int(centre[1]), HEAD] > 100
    assert diff[(abs(x - centre[0]) > 560) | (abs(y - centre[1]) > 1000)].max() == 0
    assert diff[int(centre[1]) - 200, HEAD + 200] == 0                        # nothing between the points


def test_shudder_moves_then_settles(fx, room, matte):
    lines = np.zeros_like(room)
    lines[:, ::40] = 255
    moved = [abs(fx.render(Shot(Kind.SHUDDER, i), lines, None, matte).astype(int) - lines).mean() for i in range(10)]
    assert moved[0] > 5 * moved[9]


def test_fade_goes_from_live_to_room(fx, room):
    white, black = np.full_like(room, 255), np.zeros_like(room)
    levels = [int(fx.render(Shot(Kind.FADE, i), black, white)[500, 500, 0]) for i in range(5)]
    assert levels == sorted(levels, reverse=True) and 255 > levels[0] > 200 and 0 < levels[4] < 60


@pytest.mark.parametrize("step", range(4))
def test_empty_matte_does_not_crash(fx, room, live, step):
    out = fx.render(Shot(Kind.BLINK, step), room, live if step == 0 else None, np.zeros((540, 960), np.float32))
    assert out.shape == (H, W, 3) and out.dtype == np.uint8
