import math
import random

from market_bot.eyes import EyeController
from market_bot.motion import Eye, render_eye


def _shape(eye):
    return (eye.opening, eye.gaze, eye.gaze_y, eye.width, eye.upper_lid, eye.lower_lid)


def test_eye_controller_is_seeded_smooth_and_mode_changes_start_without_a_jump():
    first = EyeController(random.Random(47))
    second = EyeController(random.Random(47))
    first.set_mode("idle", 10.0)
    second.set_mode("idle", 10.0)
    assert first.frame(10.2) == second.frame(10.2)

    before = first.frame(10.4)
    first.set_mode("listening", 10.4)
    at_change = first.frame(10.4)
    assert _shape(at_change) == _shape(before)
    after = first.frame(10.42)
    assert max(abs(a - b) for a, b in zip(_shape(at_change), _shape(after), strict=True)) < 0.08


def test_blink_continues_across_mode_change_and_has_a_visible_hold():
    controller = EyeController(random.Random(9))
    controller.set_mode("idle", 0.0)
    controller._next_blink = 1.0
    assert controller.frame(1.08).opening < 0.6
    controller.set_mode("thinking", 1.08)
    assert controller.frame(1.16).opening == 0
    assert controller.frame(1.30).opening > 0


def test_all_mode_transitions_remain_continuous_with_emphasis_and_a_closed_blink():
    controller = EyeController(random.Random(8))
    controller.set_mode("idle", 0.0)
    controller._next_blink = 0.5
    names = ("wake", "listening", "thinking", "talking", "settle", "idle")
    now = 0.0
    for mode in names:
        now += 0.6
        before = controller.frame(now, emphasis=0.7)
        controller.set_mode(mode, now)
        changed = controller.frame(now, emphasis=0.7)
        assert _shape(changed) == _shape(before)
        after = controller.frame(now + 0.02, emphasis=0.7)
        assert max(abs(a - b) for a, b in zip(_shape(changed), _shape(after), strict=True)) < 0.12

    controller._next_blink = now + 0.4
    closed_at = now + 0.54
    controller.frame(now + 0.4, emphasis=0.7)
    closed = controller.frame(closed_at, emphasis=0.7)
    assert closed.opening == 0
    controller.set_mode("thinking", closed_at)
    assert controller.frame(closed_at, emphasis=0.7).opening == 0
    assert controller.frame(closed_at + 0.02, emphasis=0.7).opening == 0


def test_idle_and_listening_have_irregular_gaze_motion_with_listening_mostly_centered():
    idle = EyeController(random.Random(130))
    idle.set_mode("idle", 0.0)
    idle_samples = [idle.frame(i / 20).gaze for i in range(20 * 45)]
    assert max(idle_samples) - min(idle_samples) > 0.55

    listening = EyeController(random.Random(130))
    listening.set_mode("listening", 0.0)
    listening_samples = [listening.frame(i / 20).gaze for i in range(20 * 45)]
    assert max(listening_samples) - min(listening_samples) > 0.08
    assert max(map(abs, listening_samples)) < 0.2


def test_idle_side_glance_returns_to_center_after_a_short_fixation():
    controller = EyeController(random.Random(0))
    controller.set_mode("idle", 0.0)
    controller._next_gaze = 0.0
    controller.frame(0.0)
    assert controller._return_at is not None
    glance = controller.frame(controller._tracks["gaze"][2] + controller._tracks["gaze"][3])
    assert abs(glance.gaze) > 0.25
    return_at = controller._return_at
    controller.frame(return_at)
    returning = controller.frame(return_at + 0.5)
    assert abs(returning.gaze) < 0.08


def test_modes_have_distinct_eye_shapes_and_thinking_glances_upward():
    controller = EyeController(random.Random(22))
    controller.set_mode("listening", 0.0)
    listening = controller.frame(0.5)
    controller.set_mode("thinking", 1.0)
    thinking = controller.frame(1.42)
    controller.set_mode("talking", 2.0)
    talking = controller.frame(2.42)
    assert listening != thinking != talking
    assert thinking.upper_lid > listening.upper_lid
    assert thinking.gaze_y < -0.1


def test_raster_clamps_nonfinite_and_extreme_geometry_and_keeps_legacy_eye_positions():
    legacy = Eye(0.8, 0.5)
    assert legacy.gaze_y == 0 and legacy.width == 1
    raster = render_eye(Eye(float("nan"), math.inf, -math.inf, 500, -10, math.nan))
    assert len(raster) == 512
    assert all(0 <= pixel <= 255 for pixel in raster)
    assert render_eye(Eye(1, -1)) != render_eye(Eye(1, 1))
    assert render_eye(Eye(1, 0, -0.8)) != render_eye(Eye(1, 0, 0.8))
    assert render_eye(Eye(1, 0, 0, 1, 0.7, 0)) != render_eye(Eye(1))


def test_blink_closes_the_aperture_and_partial_closure_keeps_oval_width():
    width, height = 128, 32

    def lit_points(raster):
        return [
            (x, y)
            for y in range(height)
            for x in range(width)
            if raster[x + width * (y // 8)] & (1 << (y % 8))
        ]

    open_points = lit_points(render_eye(Eye(1), width, height))
    partial_points = lit_points(render_eye(Eye(0.45), width, height))
    closed_points = lit_points(render_eye(Eye(0), width, height))
    assert len(closed_points) <= 60
    assert min(x for x, _ in partial_points) == min(x for x, _ in open_points)
    assert max(x for x, _ in partial_points) == max(x for x, _ in open_points)
