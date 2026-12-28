import sys
from unittest.mock import Mock

import pytest

from mobile_world.core import cli
from mobile_world.core.subcommands import test as test_command


@pytest.mark.parametrize("success", [True, False])
def test_ad_hoc_task_exit_status(monkeypatch, capsys, success):
    goal = "Open the settings screen"
    result = {"success": success, "goal": goal}
    if success:
        result["steps"] = 2
    else:
        result["error"] = "runner failed"

    run = Mock(return_value=result)
    monkeypatch.setattr(test_command, "run_user_task", run)
    monkeypatch.setattr(
        sys, "argv", ["mw", "test", "--agent-type", "mock", "--device", "test-device", goal]
    )

    if success:
        assert cli.main() is None
        assert "Test Task Completed!" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
        assert "runner failed" in capsys.readouterr().out

    run.assert_called_once()
    assert run.call_args.kwargs["goal"] == goal
