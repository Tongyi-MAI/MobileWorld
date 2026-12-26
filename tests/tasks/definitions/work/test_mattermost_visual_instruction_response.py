import subprocess
from unittest.mock import Mock

import pytest

from mobile_world.tasks.definitions.work import mattermost_visual_instruction_response as task


@pytest.mark.parametrize("existing", [None, "bridge", "entrypoint"])
def test_whiteboard_route_is_scoped_and_idempotent(monkeypatch, existing):
    monkeypatch.setattr(task.os.path, "isfile", lambda path: path == "/.dockerenv")
    target = ["-d", "10.0.2.2/32", "-p", "tcp", "--dport", "6800", "-j", "REDIRECT"]
    bridge = ["-i", "br+", *target]
    rules = {None: [], "bridge": [bridge], "entrypoint": [target]}[existing]

    def iptables(cmd, **kwargs):
        assert cmd[:5] == ["iptables", "-w", "5", "-t", "nat"]
        if cmd[5:7] == ["-C", "PREROUTING"]:
            return subprocess.CompletedProcess(cmd, 0 if cmd[7:] in rules else 1)
        assert cmd[5:8] == ["-I", "PREROUTING", "1"]
        assert kwargs["check"]
        rules.insert(0, cmd[8:])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(task.subprocess, "run", iptables)
    task._ensure_whiteboard_route()
    task._ensure_whiteboard_route()
    assert rules == [target if existing == "entrypoint" else bridge]


def test_whiteboard_route_does_not_change_host_rules(monkeypatch):
    monkeypatch.setattr(task.os.path, "isfile", lambda _: False)
    run = Mock()
    monkeypatch.setattr(task.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="MobileWorld container"):
        task._ensure_whiteboard_route()
    run.assert_not_called()


def test_unavailable_mattermost_stops_before_seeding(monkeypatch):
    monkeypatch.setattr(task.mattermost, "start_mattermost_backend", lambda: True)
    monkeypatch.setattr(task, "_ensure_whiteboard_route", lambda: None)
    monkeypatch.setattr(task, "urlopen", Mock(side_effect=ConnectionRefusedError))
    monkeypatch.setattr(task.time, "sleep", lambda _: None)
    monkeypatch.setattr(task.time, "monotonic", Mock(side_effect=[0, 1, 100]))
    cli = Mock()
    monkeypatch.setattr(task.mattermost, "MattermostCLI", cli)

    assert task.MattermostVisualInstructionResponseTask().initialize_task_hook(None) is False
    cli.assert_not_called()
