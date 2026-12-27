import json
from types import SimpleNamespace

import pytest

from mobile_world.core.eval_server import worker
from mobile_world.core.log_viewer import utils


@pytest.fixture
def suite(monkeypatch):
    """A 2-task fake suite: 1 standard, 1 MCP."""
    tags = {"S1": set(), "M1": {"agent-mcp"}}
    registry = SimpleNamespace(
        tasks={n: SimpleNamespace(task_tags=t) for n, t in tags.items()},
        has_task=lambda n: n in tags,
        get_task=lambda n: SimpleNamespace(task_tags=tags[n]),
    )
    monkeypatch.setattr(utils, "_task_registry", registry)


def _task(root, name, score):
    folder = root / name
    folder.mkdir()
    traj = {"0": {"traj": [{"step": 1, "action": {"action_type": "click"}}]}}
    (folder / "traj.json").write_text(json.dumps(traj))
    (folder / "result.txt").write_text(f"score: {score}\nreason: test")


def test_breakdown_scores_are_stored(suite, tmp_path):
    _task(tmp_path, "S1", 1.0)
    _task(tmp_path, "M1", 0.0)
    results = worker._parse_eval_results(str(tmp_path))
    assert results["scores_json"] is not None
    scores = json.loads(results["scores_json"])
    assert scores["standard_success"] == 1
    assert scores["mcp_finished"] == 1


def test_reported_counts_match_reported_rate(suite, tmp_path):
    _task(tmp_path, "S1", 1.0)
    _task(tmp_path, "M1", 0.0)
    results = worker._parse_eval_results(str(tmp_path))
    assert results["successful_tasks"] / results["total_tasks"] == pytest.approx(
        results["success_rate"]
    )
