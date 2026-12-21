from types import SimpleNamespace

from mobile_world.runtime.app_helpers import mastodon
from mobile_world.tasks.definitions.mastodon.mastodon_get_server_info import (
    MastodonGetServerInfoTask,
)
from mobile_world.tasks.definitions.mastodon.mastodon_server_info_report import (
    MastodonServerInfoReportTask,
)


def test_set_owner_web_session_cookie_invokes_adb_and_never_raises(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(mastodon.subprocess, "run", fake_run)
    mastodon.set_owner_web_session_cookie("emulator-5554")

    assert len(calls) == 1
    assert calls[0][:4] == ["adb", "-s", "emulator-5554", "shell"]
    assert "am force-stop com.android.chrome" in calls[0][4]
    assert "_mastodon_session" in calls[0][4]
    assert mastodon.OWNER_WEB_SESSION_COOKIE in calls[0][4]

    def boom(*args, **kwargs):
        raise RuntimeError("adb down")

    monkeypatch.setattr(mastodon.subprocess, "run", boom)
    mastodon.set_owner_web_session_cookie("emulator-5554")


def test_owner_admin_tasks_switch_web_session_in_init_hook(monkeypatch):
    switched = []
    monkeypatch.setattr(mastodon, "start_mastodon_backend", lambda: True)
    monkeypatch.setattr(mastodon, "set_owner_web_session_cookie", lambda dev: switched.append(dev))

    controller = SimpleNamespace(device="emulator-5554")
    assert MastodonGetServerInfoTask().initialize_task_hook(controller) is True
    assert MastodonServerInfoReportTask().initialize_task_hook(controller) is True
    assert switched == ["emulator-5554", "emulator-5554"]
