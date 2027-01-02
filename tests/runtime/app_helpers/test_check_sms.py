from types import SimpleNamespace

import pytest

from mobile_world.runtime.app_helpers import system

CONTROLLER = SimpleNamespace(device="emulator-5554")
COLUMNS = ("_id", "thread_id", "address", "date", "date_sent", "read", "type", "body", "seen")


def _fake_sent_sms(monkeypatch, *messages):
    """Answer ``content query`` with these ``(address, body)`` rows and the requested columns."""

    def fake_execute_adb(command, **kwargs):
        columns = COLUMNS
        if "--projection" in command:
            columns = command.split("--projection ")[1].split()[0].split(":")
        rows = []
        for index, (address, body) in enumerate(messages):
            values = {
                "_id": 28 + index,
                "thread_id": 3,
                "address": address,
                "date": 1767250116000 + index,
                "date_sent": 0,
                "read": 1,
                "type": 2,
                "body": body,
                "seen": 1,
            }
            rows.append(f"Row: {index} " + ", ".join(f"{c}={values[c]}" for c in columns))
        return SimpleNamespace(success=True, output="\n".join(rows), error="")

    monkeypatch.setattr(system, "execute_adb", fake_execute_adb)


@pytest.mark.parametrize(
    ("phone_number", "right_body", "wrong_body", "content"),
    [
        # the forecast temperature is also part of the recipient's number
        ("100077788236", "明天白天晴，10度", "明天白天晴，25度", ["晴", "10"]),
        # the expected count is also part of the timestamp
        ("16655342", "任务数量：116", "任务数量：50", "116"),
        # the expected answer is also part of the timestamp
        ("14058298746", "250 fewer hours", "90 fewer hours", "250"),
        # the expected count is also the row id
        (
            "177663344",
            "BAVS: audio-visual segmentation, 'audio' appears 28 times",
            "BAVS: audio-visual segmentation, 'audio' appears 5 times",
            ["BAVS", "audio", "visual", "segmentation", "28"],
        ),
    ],
)
def test_check_sms_looks_for_content_in_the_message_only(
    monkeypatch, phone_number, right_body, wrong_body, content
):
    _fake_sent_sms(monkeypatch, (phone_number, right_body))
    assert system.check_sms_via_adb(CONTROLLER, phone_number, content)

    _fake_sent_sms(monkeypatch, (phone_number, wrong_body))
    assert not system.check_sms_via_adb(CONTROLLER, phone_number, content)


def test_check_sms_needs_the_right_recipient(monkeypatch):
    _fake_sent_sms(monkeypatch, ("10086", "hello, sent for 13900139000"))
    assert not system.check_sms_via_adb(CONTROLLER, "13900139000", "hello")

    _fake_sent_sms(monkeypatch, ("10086", "other"), ("+13900139000", "Hello,\nthere"))
    assert system.check_sms_via_adb(CONTROLLER, "13900139000", ["hello", "there"])
