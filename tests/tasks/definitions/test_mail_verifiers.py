import datetime
from types import SimpleNamespace

import pytest

from mobile_world.tasks.definitions.gmail import (
    download_send_receipt,
    graduation_mass_email,
    suggest_paper,
)

# A correct email for each task
CASES = {
    "suggest_paper": (
        suggest_paper,
        suggest_paper.SuggestPaperTask,
        {
            "to": "tony101@email.com",
            "subject": "RE: Literature Review Suggestions",
            "body": "Denoising Diffusion Probabilistic Models. Langevin, 9.46, 3.17, LSUN, 256x256",
            "attachments": [{"name": "ddpm.pdf"}],
        },
    ),
    "download_send_receipt": (
        download_send_receipt,
        download_send_receipt.DownloadSendReceiptTask,
        {
            "to": "treasurer@gmail.com",
            "subject": "Proof of purchase",
            "body": "The total was $5.08.",
            "attachments": [{"name": "receipt.jpg"}],
        },
    ),
    "graduation_mass_email": (
        graduation_mass_email,
        graduation_mass_email.GraduationMassEmailTask,
        {
            "to": "bob@gmail.com, alice@gmail.com, dave@gmail.com, carl@gmail.com",
            "subject": "Graduation Party",
            "body": "Don't forget about this year's graduation party! More details coming soon.",
            "attachments": [],
        },
    ),
}


def get_score(monkeypatch, name, **changes):
    module, task_class, email = CASES[name]
    party = datetime.datetime(2026, 5, 9, 18, tzinfo=datetime.UTC)
    event = {"title": "Graduation Party", "start_ts": int(party.timestamp())}
    monkeypatch.setattr(module, "get_sent_email_info", lambda: {**email, **changes})
    monkeypatch.setattr(module, "get_calendar_events", lambda: [event], raising=False)
    monkeypatch.setattr(module, "execute_adb", lambda *_, **__: SimpleNamespace(success=True))
    task = task_class()
    task.initialized = True
    result = task.is_successful(object())
    return result[0] if isinstance(result, tuple) else result


@pytest.mark.parametrize("name", CASES)
def test_correct_email_passes(monkeypatch, name):
    assert get_score(monkeypatch, name) == 1.0


@pytest.mark.parametrize(("old", "new"), [("'", "’"), ("'", "‘"), ("! ", "!\n\n"), ("! ", "!  ")])
def test_graduation_ignores_typing_differences(monkeypatch, old, new):
    body = CASES["graduation_mass_email"][2]["body"].replace(old, new)
    assert get_score(monkeypatch, "graduation_mass_email", body=body) == 1.0


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize(
    "changes",
    [
        {"to": "someone@example.com"},
        {"subject": ""},
        {"body": "hello"},
        {"attachments": [{"name": "other.pdf"}]},
    ],
    ids=["recipient", "subject", "body", "attachment"],
)
def test_wrong_email_fails(monkeypatch, name, changes):
    assert get_score(monkeypatch, name, **changes) == 0.0
