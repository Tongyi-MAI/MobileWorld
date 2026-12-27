"""Tests for screenshot-aware stuck-loop early stopping in the task runner."""

from unittest.mock import MagicMock

from PIL import Image

from mobile_world.core.runner import _execute_single_task
from mobile_world.runtime.utils.models import CLICK, WAIT, JSONAction, Observation


def _solid_image(rgb: tuple[int, int, int]) -> Image.Image:
    return Image.new("RGB", (32, 32), color=rgb)


def _make_harness(actions: list[JSONAction], screens: list[Image.Image]):
    """Build lightweight mock env, agent, and traj_logger for _execute_single_task."""
    env = MagicMock()
    env.get_task_goal.return_value = "test goal"
    env.initialize_task.return_value = Observation(screenshot=screens[0])

    screen_idx = {"i": 0}

    def _exec(_action):
        screen_idx["i"] = min(screen_idx["i"] + 1, len(screens) - 1)
        return Observation(screenshot=screens[screen_idx["i"]])

    env.execute_action.side_effect = _exec
    env.get_task_score.return_value = (0.0, "incomplete")
    env.tear_down_task.return_value = "ok"

    agent = MagicMock()
    step_idx = {"i": 0}

    def _predict(_obs):
        idx = min(step_idx["i"], len(actions) - 1)
        step_idx["i"] += 1
        return f"pred_{idx}", actions[idx]

    agent.predict.side_effect = _predict
    agent.get_total_token_usage.return_value = {}

    traj_logger = MagicMock()
    return env, agent, traj_logger


def test_stuck_loop_early_stops_when_action_and_screen_unchanged():
    same_click = JSONAction(action_type=CLICK, x=500, y=500)
    frozen = _solid_image((10, 20, 30))
    env, agent, traj_logger = _make_harness([same_click] * 10, [frozen] * 11)

    steps, _ = _execute_single_task(
        env, agent, "stuck_task", max_step=10, traj_logger=traj_logger, max_repeat_steps=3
    )

    assert steps == 3
    env.get_task_score.assert_called_once_with(task_type="stuck_task")
    env.tear_down_task.assert_called_once_with(task_type="stuck_task")
    agent.done.assert_called_once()


def test_same_coordinate_across_changing_screens_does_not_early_stop():
    """Multi-page onboarding wizards often tap the exact same bottom-right coordinate."""
    next_btn = JSONAction(action_type=CLICK, x=629, y=1189)
    pages = [_solid_image((i * 40, i * 20, 100)) for i in range(6)]
    env, agent, traj_logger = _make_harness([next_btn] * 5, pages)

    steps, _ = _execute_single_task(
        env, agent, "onboarding_task", max_step=5, traj_logger=traj_logger, max_repeat_steps=3
    )

    assert steps == 5


def test_different_actions_on_frozen_screen_reset_streak():
    a1 = JSONAction(action_type=CLICK, x=100, y=100)
    a2 = JSONAction(action_type=CLICK, x=200, y=200)
    frozen = _solid_image((50, 50, 50))
    env, agent, traj_logger = _make_harness([a1, a1, a2, a2, a1], [frozen] * 6)

    steps, _ = _execute_single_task(
        env, agent, "alternating_task", max_step=5, traj_logger=traj_logger, max_repeat_steps=3
    )

    assert steps == 5


def test_wait_actions_are_exempt_from_early_stop():
    wait_action = JSONAction(action_type=WAIT)
    frozen = _solid_image((0, 0, 0))
    env, agent, traj_logger = _make_harness([wait_action] * 5, [frozen] * 6)

    steps, _ = _execute_single_task(
        env, agent, "wait_task", max_step=5, traj_logger=traj_logger, max_repeat_steps=3
    )

    assert steps == 5


def test_disabled_by_default_preserves_full_max_step():
    same_click = JSONAction(action_type=CLICK, x=500, y=500)
    frozen = _solid_image((10, 20, 30))
    env, agent, traj_logger = _make_harness([same_click] * 6, [frozen] * 7)

    steps, _ = _execute_single_task(
        env, agent, "default_disabled_task", max_step=6, traj_logger=traj_logger
    )

    assert steps == 6
