"""Checking a vendor's quantities against the material order list."""
from __future__ import annotations

import pytest

from cutlist_engine.saas.vendor_check import check_vendor, normalise_check, sheet_sqft

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture


def _order(planned=4, net=3.4, hardware=(), suggested=False, tape=(), warnings=()):
    return {
        "boards": [{"key": "board:default", "name": "18 mm board", "planned": planned, "net_sheets": net,
                    "sheet_mm": (2440.0, 1220.0)}],
        "laminates": [], "tape": list(tape), "hardware": list(hardware),
        "hardware_is_suggested": suggested, "warnings": list(warnings),
    }


def _board_row(quantity, unit="sheets", rate=None, **order):
    check = check_vendor(_order(**order), {"sheet_unit": unit, "lines": {"board:default": {"quantity": quantity, "rate": rate}}})
    return check["rows"][0], check


@pytest.mark.parametrize("quantity, status", [
    (3, "short"),  # the parts alone are 3.4 sheets
    (4, "match"),
    (5, "fair"),  # one spare sheet is never questioned
    (6, "ask"),
    (0, "short"),
])
def test_sheet_counts(quantity, status):
    assert _board_row(quantity)[0]["status"] == status


def test_fewer_sheets_than_the_plan_is_possible_but_tight():
    assert _board_row(4, planned=5, net=3.9)[0]["status"] == "tight"


@pytest.mark.parametrize("planned, quantity, status", [
    (10, 11, "fair"), (10, 12, "ask"), (20, 22, "fair"), (20, 23, "ask"), (1, 2, "fair"), (1, 3, "ask"),
])
def test_the_allowance_grows_with_the_job(planned, quantity, status):
    assert _board_row(quantity, planned=planned, net=planned * 0.85)[0]["status"] == status


@pytest.mark.parametrize("sqft, status", [
    (100, "short"), (120, "match"), (128, "match"), (160, "fair"), (161, "ask"),
])
def test_square_feet_are_compared_with_the_same_rules(sqft, status):
    row, _ = _board_row(sqft, unit="sqft")
    assert row["plan"] == 128 and row["status"] == status


def test_sheet_area_is_what_the_trade_calls_it():
    assert sheet_sqft(2440, 1220) == 32
    assert sheet_sqft(2800, 2070) == pytest.approx(62.39, abs=0.01)


def test_the_extra_is_priced_only_when_it_is_questioned():
    row, check = _board_row(7, rate=2500)
    assert row["extra"] == 3 and row["extra_cost"] == 7500 and check["extra_cost"] == 7500 and check["extra_cost_complete"]
    assert _board_row(5, rate=2500)[1]["extra_cost"] == 0
    assert not _board_row(7)[1]["extra_cost_complete"]


def test_tape_and_hardware():
    tape = [{"board_thickness": 18.0, "thickness": 2, "planned_m": 50.0, "quantity": 55}]
    hinges = [{"item": "Hinges", "detail": "", "quantity": 8}]
    key = "tape:18:2"

    def status(quantity, which=key, **extra):
        check = check_vendor(_order(tape=tape, hardware=hinges, **extra), {"lines": {which: {"quantity": quantity}}})
        return next(r["status"] for r in check["rows"] if r["key"] == which)

    assert [status(q) for q in (40, 50, 60, 61)] == ["short", "match", "fair", "ask"]
    assert [status(q, "hardware:Hinges") for q in (6, 8, 9)] == ["short", "match", "ask"]
    # A suggested count is our guess, so a difference is not the vendor's problem.
    assert status(12, "hardware:Hinges", suggested=True) == "unsure"


def test_two_hardware_lines_with_the_same_name_stay_separate():
    same = [{"item": "Hinges", "detail": "", "quantity": 8}, {"item": "Hinges", "detail": "", "quantity": 4}]
    rows = check_vendor(_order(hardware=same), None)["rows"]
    assert len({r["key"] for r in rows}) == len(rows)


def test_the_message_asks_and_does_not_accuse():
    _, check = _board_row(7, rate=2500)
    assert "your quote has 7 sheets, our plan needs 4 sheets" in check["message"]
    assert "extra 3 sheets" in check["message"] and "2500" not in check["message"]
    assert _board_row(5)[1]["message"] == ""  # nothing to ask


def test_blank_lines_are_not_judged_and_lost_lines_are_reported():
    check = check_vendor(_order(), {"lines": {"laminate:A": {"quantity": 5}, "board:default": {"quantity": ""}}})
    assert check["checked"] == 0 and check["questions"] == 0 and check["dropped"] == 1


def test_model_warnings_are_passed_on():
    assert check_vendor(_order(warnings=["Fix the model"]), None)["warnings"] == ["Fix the model"]


@pytest.mark.parametrize("bad", [
    [], {"sheet_unit": "kg"}, {"lines": [1]}, {"lines": {"a": 1}}, {"lines": {"a": {"quantity": -1}}},
    {"lines": {"a": {"quantity": "x"}}}, {"lines": {"a": {"quantity": "nan"}}}, {"lines": {"a": {"quantity": "inf"}}},
    {"lines": {"a": {"quantity": 1, "rate": -5}}},
])
def test_bad_numbers_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_check(bad)


def test_check_over_the_api(client, monkeypatch):  # noqa: F811
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    token = _signup(client, "check@example.com")["token"]
    project = _described_project(client, token)
    base, headers = f"/api/projects/{project['id']}", _auth(token)
    url = f"{base}/vendor-check"

    empty = client.get(url, headers=headers)
    assert empty.status_code == 200, empty.text
    board = next(r for r in empty.json()["rows"] if r["key"] == "board:default")
    net = next(b for b in client.get(f"{base}/order", headers=headers).json()["boards"] if b["key"] == "board:default")
    assert 0 < net["net_sheets"] <= net["planned"] == board["plan"]

    numbers = {"vendor": "Ravi", "lines": {"board:default": {"quantity": board["plan"] + 4, "rate": 2500}}}
    saved = client.put(url, json=numbers, headers=headers).json()
    assert saved["questions"] == 1 and saved["extra_cost"] == 10000 and saved["message"].startswith("Hello Ravi,")
    assert client.put(url, json={"sheet_unit": "kg"}, headers=headers).status_code == 422

    # Spares the designer adds for themselves do not excuse the vendor's extra.
    client.put(f"{base}/order", json={"spare": {"board:default": 4}}, headers=headers)
    assert client.get(url, headers=headers).json()["questions"] == 1

    # The numbers survive a re-run and never reach the engine.
    rerun = client.post(f"{base}/jobs", headers=headers).json()
    process_claimed_job(rerun["job_id"])
    again = client.get(url, headers=headers)
    assert again.status_code == 200 and again.json()["settings"]["vendor"] == "Ravi"

    other = _auth(_signup(client, "nosy@example.com")["token"])
    assert client.get(url, headers=other).status_code == 404
    assert client.put(url, json={}, headers=other).status_code == 404
    assert "Ravi" not in client.get(client.post(f"{base}/share", headers=headers).json()["share_url"]).text
