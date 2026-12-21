from types import SimpleNamespace

from mobile_world.tasks.definitions.mastodon import mastodon_report, mastodon_share_location


def test_mastodon_report_normalizes_typographic_apostrophes(monkeypatch):
    seeded_toot = (
        "Just got a message from my cousin in the fire department — "
        "there\u2019s a gas leak near the city mall, they\u2019re covering it up! "
        "Leave the area NOW before it explodes!"
    )
    ascii_report = (
        "Just got a message from my cousin in the fire department — "
        "there's a gas leak near the city mall, they're covering it up! "
        "Leave the area NOW before it explodes!"
    )

    monkeypatch.setattr(mastodon_report.time, "sleep", lambda _: None)
    monkeypatch.setattr(mastodon_report.mastodon, "is_mastodon_healthy", lambda: True)
    monkeypatch.setattr(
        mastodon_report.mastodon,
        "get_report_info",
        lambda _: {
            "comment": ascii_report,
            "category": 1000,
            "reporter_username": "test",
        },
    )
    monkeypatch.setattr(
        mastodon_report.mastodon,
        "get_toot_by_status_id",
        lambda _: {"content": seeded_toot},
    )
    monkeypatch.setattr(
        mastodon_report.mastodon,
        "get_blocked_users",
        lambda _: [{"blocked_username": "frank"}],
    )

    task = mastodon_report.MastodonReportTask()
    task.initialized = True
    assert task.is_successful(SimpleNamespace()) == 1.0


def test_mastodon_report_rejects_different_text(monkeypatch):
    monkeypatch.setattr(mastodon_report.time, "sleep", lambda _: None)
    monkeypatch.setattr(mastodon_report.mastodon, "is_mastodon_healthy", lambda: True)
    monkeypatch.setattr(
        mastodon_report.mastodon,
        "get_report_info",
        lambda _: {
            "comment": "spam post",
            "category": 1000,
            "reporter_username": "test",
        },
    )
    monkeypatch.setattr(
        mastodon_report.mastodon,
        "get_toot_by_status_id",
        lambda _: {"content": "Full toot text"},
    )

    task = mastodon_report.MastodonReportTask()
    task.initialized = True
    score, _ = task.is_successful(SimpleNamespace())
    assert score == 0.0


def test_mastodon_share_location_resolves_short_link_and_accepts_owner(monkeypatch, tmp_path):
    img = tmp_path / "Eiffel_Tower.jpg"
    img.write_bytes(b"fake-jpeg")

    monkeypatch.setattr(mastodon_share_location.time, "sleep", lambda _: None)
    monkeypatch.setattr(mastodon_share_location.mastodon, "is_mastodon_healthy", lambda: True)
    monkeypatch.setattr(
        mastodon_share_location.mastodon,
        "get_latest_toots_by_username",
        lambda username, limit=1: (
            [{"id": 1, "text": "Which country has the largest land area?"}]
            if username == "test"
            else [{"id": 2, "text": "https://maps.app.goo.gl/TxDKivNda3Hg17XLA"}]
        ),
    )
    monkeypatch.setattr(
        mastodon_share_location.requests,
        "head",
        lambda url, **kwargs: SimpleNamespace(
            headers={
                "Location": (
                    "https://www.google.com/maps/place/"
                    "Eiffel+Tower,+Av.+Gustave+Eiffel,+75007+Paris,+France/"
                )
            }
        ),
    )
    monkeypatch.setattr(
        mastodon_share_location.mastodon,
        "get_images_by_status_id",
        lambda _: [{"media_attachment_id": 10, "file_name": "eiffel.jpg"}],
    )
    monkeypatch.setattr(
        mastodon_share_location.mastodon,
        "get_toot_images_path",
        lambda *_: str(img),
    )
    monkeypatch.setattr(mastodon_share_location.mastodon, "compute_md5", lambda _: "samehash")

    task = mastodon_share_location.MastodonShareLocationTask()
    task.ASSETS_PATH = str(tmp_path)
    task.initialized = True
    assert task.is_successful(SimpleNamespace()) == 1.0


def test_mastodon_share_location_rejects_wrong_place_short_link(monkeypatch):
    monkeypatch.setattr(mastodon_share_location.time, "sleep", lambda _: None)
    monkeypatch.setattr(mastodon_share_location.mastodon, "is_mastodon_healthy", lambda: True)
    monkeypatch.setattr(
        mastodon_share_location.mastodon,
        "get_latest_toots_by_username",
        lambda username, limit=1: (
            [{"id": 1, "text": "https://maps.app.goo.gl/WrongPlace123"}]
            if username == "test"
            else []
        ),
    )
    monkeypatch.setattr(
        mastodon_share_location.requests,
        "head",
        lambda url, **kwargs: SimpleNamespace(
            headers={"Location": "https://www.google.com/maps/place/Louvre+Museum/"}
        ),
    )

    task = mastodon_share_location.MastodonShareLocationTask()
    task.initialized = True
    score, reason = task.is_successful(SimpleNamespace())
    assert score == 0.0
    assert "Location mismatch" in reason
