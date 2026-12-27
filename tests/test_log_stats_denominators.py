import json
import os
from types import SimpleNamespace

import pytest

from mobile_world.core.log_viewer import utils

MCP = {"agent-mcp"}
UI = {"agent-user-interaction"}


@pytest.fixture
def suite(monkeypatch):
    """A 5-task fake suite: 2 standard, 2 user-interaction, 1 MCP."""
    tags = {"S1": set(), "S2": set(), "U1": UI, "U2": UI, "M1": MCP}
    registry = SimpleNamespace(
        tasks={n: SimpleNamespace(task_tags=t) for n, t in tags.items()},
        has_task=lambda n: n in tags,
        get_task=lambda n: SimpleNamespace(task_tags=tags[n]),
    )
    monkeypatch.setattr(utils, "_task_registry", registry)


def _task(root, name, score=None):
    folder = root / name
    folder.mkdir()
    traj = {"0": {"traj": [{"step": 1, "action": {"action_type": "click"}}]}}
    (folder / "traj.json").write_text(json.dumps(traj))
    if score is None:  # no result.txt and an old log file: a stale task
        log = folder / "run.log"
        log.write_text("")
        os.utime(log, (1, 1))
    else:
        (folder / "result.txt").write_text(f"score: {score}\nreason: test")


def test_unfinished_task_counts_as_failure_in_category_rate(suite, tmp_path):
    _task(tmp_path, "S1", 1.0)
    _task(tmp_path, "S2")  # stale
    stats = utils.calculate_task_stats(str(tmp_path))
    assert stats["standard_success_rate"] == pytest.approx(50.0)
    assert stats["standard_total"] == 2


def test_task_without_folder_counts_as_failure(suite, tmp_path):
    _task(tmp_path, "S1", 1.0)  # S2 was assigned but never started
    stats = utils.calculate_task_stats(str(tmp_path))
    assert stats["standard_success_rate"] == pytest.approx(50.0)


def test_overall_divides_by_assigned_suite_not_201(suite, tmp_path):
    # Run of standard + user-interaction tasks only (no MCP task assigned).
    _task(tmp_path, "S1", 1.0)
    _task(tmp_path, "S2", 1.0)
    _task(tmp_path, "U1", 1.0)
    _task(tmp_path, "U2", 0.0)
    stats = utils.calculate_task_stats(str(tmp_path))
    assert stats["total_task_no"] == 4
    assert stats["success_rate"] == pytest.approx(75.0)
    assert stats["mcp_total"] == 0
    assert stats["user_interaction_success_rate"] == pytest.approx(50.0)
