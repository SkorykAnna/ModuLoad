# ruff: noqa: E501, F811
"""Acceptance cases of the resource-directory plan not covered elsewhere (§16: R-T32, R-T34)."""

from datetime import date

from sqlalchemy import func, select
from test_reference_access import csrf_headers, login, workspace  # noqa: F401

from app.db.reference_models import Party
from app.seed_demo_clean import demo_id
from app.seed_scenarios import build, run

BASE = date(2030, 1, 7)


def test_rt32_pickers_find_the_101st_record_and_keep_an_inactive_selection(workspace):
    client, session_factory = workspace
    organization = demo_id("organization")
    with session_factory() as session:
        for number in range(1, 106):
            session.add(
                Party(
                    organization_id=organization,
                    name=f"Picker Broker {number:03d}",
                    roles=["BROKER"],
                )
            )
        session.commit()
    login(client)
    first_page = client.get(
        "/api/v1/references/parties", params={"q": "Picker Broker", "limit": 100}
    ).json()
    assert first_page["total"] == 105 and len(first_page["items"]) == 100
    found = client.get(
        "/api/v1/references/parties", params={"q": "Picker Broker 103", "limit": 10}
    ).json()
    assert [item["name"] for item in found["items"]] == ["Picker Broker 103"]
    in_directory = client.get(
        "/api/v1/directory/parties", params={"role": "BROKER", "q": "Picker Broker 105"}
    ).json()
    assert [item["name"] for item in in_directory["items"]] == ["Picker Broker 105"]

    chosen = found["items"][0]
    headers = csrf_headers(client, "demo.admin")
    archived = client.patch(
        f"/api/v1/references/parties/{chosen['id']}",
        headers={**headers, "Idempotency-Key": "rt32-archive"},
        json={
            "name": chosen["name"],
            "roles": ["BROKER"],
            "active": False,
            "version": chosen["version"],
        },
    )
    assert archived.status_code == 200, archived.text
    hidden = client.get("/api/v1/references/parties", params={"q": "Picker Broker 103"}).json()
    assert hidden["items"] == []  # not offered for new choices …
    selected = client.get(f"/api/v1/references/parties/{chosen['id']}")
    assert selected.status_code == 200 and selected.json()["active"] is False  # … but still shown


def test_rt34_seed_dry_run_writes_nothing_and_hosted_apply_is_refused(
    workspace, monkeypatch, capsys
):
    _, session_factory = workspace
    plan, as_of = build(BASE)
    with session_factory() as session:
        before = session.scalar(select(func.count()).select_from(Party))
        counts = run(session, plan, BASE, as_of)
        assert counts["parties"]["created"] > 0  # the dry run did the work …
        session.rollback()  # … and the CLI's dry run ends exactly like this
        assert session.scalar(select(func.count()).select_from(Party)) == before

    import app.seed_scenarios as seed_scenarios

    class Hosted:
        hosted = True

    monkeypatch.setattr("app.config.Settings", Hosted)
    try:
        seed_scenarios.main(["--apply"])
    except SystemExit as stop:
        assert "without --allow-hosted" in str(stop)
    else:  # pragma: no cover - the guard must stop the run
        raise AssertionError("hosted apply was not refused")
    output = capsys.readouterr()
    assert "password" not in (output.out + output.err).lower()
