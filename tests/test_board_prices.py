"""Each board thickness has its own sheet price."""
from __future__ import annotations

import json

import pytest

from cutlist_engine.saas.prices import board_prices, normalise_prices, reprice, update_config
from cutlist_engine.saas.storage import project_dir

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture


def _plan():
    def sheet(material, offcut=False):
        return {"material": material, "sheet_cost": 3000.0, "is_offcut_stock": offcut}

    return {
        "boards": [{"material": "default", "thickness": 18.0}, {"material": "6mm", "thickness": 6.0}],
        "sheets": [sheet("default"), sheet("default"), sheet("default", offcut=True), sheet("6mm")],
        "material_summary": {"total_material_cost": 9000.0, "sheet_cost": 0.0, "sheet_savings_vs_worst_strategy": 0},
    }


def test_each_board_is_costed_at_its_own_price():
    plan, config = _plan(), {"sheet_cost": 3000, "sheet_prices": {"6mm": 1200}}
    reprice(plan, config)
    assert [s["sheet_cost"] for s in plan["sheets"]] == [3000, 3000, 0, 1200]  # shelf offcuts stay free
    assert plan["material_summary"]["total_material_cost"] == 7200
    assert [(r["key"], r["sheets"], r["price"], r["priced"]) for r in board_prices(plan, config)] == [
        ("default", 2, 3000, True), ("6mm", 1, 1200, True),
    ]


def test_a_board_without_a_price_uses_the_main_one_and_says_so():
    rows = board_prices(_plan(), {"sheet_cost": 3000})
    assert (rows[1]["price"], rows[1]["priced"]) == (3000, False)


def test_a_plan_with_one_board_keeps_its_other_figures_in_step():
    plan = {"boards": [], "sheets": [{"material": "default", "sheet_cost": 3000.0}] * 1,
            "material_summary": {"total_material_cost": 3000, "sheet_cost": 3000, "sheet_savings_vs_worst_strategy": 2},
            "sheet_size_options": [{"sheet_count": 1, "sheet_cost": 3000, "total_cost": 3000}]}
    reprice(plan, {"sheet_cost": 2500})
    assert plan["material_summary"] == {"total_material_cost": 2500, "sheet_cost": 2500,
                                        "sheet_savings_vs_worst_strategy": 2, "cost_savings_vs_worst_strategy": 5000}
    assert plan["sheet_size_options"][0]["total_cost"] == 2500


def test_clearing_and_keeping_prices():
    config = {"sheet_cost": 3000, "sheet_prices": {"6mm": 1200}}
    assert not update_config(config, {"6mm": 1200.0, "default": None})  # nothing new
    assert update_config(config, {"6mm": None, "default": 2800.0})
    assert config == {"sheet_cost": 2800.0, "sheet_prices": {}}


@pytest.mark.parametrize("bad", [[], {"6mm": "x"}, {"6mm": -1}, {"6mm": "nan"}, {"6mm": "inf"}])
def test_bad_prices_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_prices(bad)


def test_prices_change_a_finished_plan_and_carry_forward(client):  # noqa: F811
    token = _signup(client, "prices@example.com")["token"]
    headers, project = _auth(token), _described_project(client, token)  # 18 mm carcass, 6 mm back, 3000 a sheet
    base = f"/api/projects/{project['id']}"
    thin = next(r for r in project["board_prices"] if r["key"] == "6mm")
    main = next(r for r in project["board_prices"] if r["key"] == "default")
    assert not thin["priced"] and thin["price"] == 3000

    body = {"quote": {"labour": 1000}, "board_prices": {"default": 2800, "6mm": 1200}}
    saved = client.put(f"{base}/settings", json=body, headers=headers).json()
    expected = main["sheets"] * 2800 + thin["sheets"] * 1200
    assert saved["rerun"] is False
    assert saved["project"]["result"]["material_summary"]["total_material_cost"] == expected
    assert saved["project"]["quote_totals"]["material"] == expected
    report = json.loads((project_dir(project["id"]) / "artifacts" / "report.json").read_text(encoding="utf-8"))
    assert report["material_summary"]["total_material_cost"] == expected
    assert "INR" not in (project_dir(project["id"]) / "artifacts" / "sheet_layout.html").read_text(encoding="utf-8")

    # A fresh run gets the same money from the engine itself.
    rerun = client.post(f"{base}/jobs", headers=headers).json()
    blocked = client.put(f"{base}/settings", json={"board_prices": {"6mm": 999}}, headers=headers)
    assert blocked.status_code == 409
    process_claimed_job(rerun["job_id"])
    again = client.get(base, headers=headers).json()
    assert again["result"]["material_summary"]["total_material_cost"] == expected

    assert client.put(f"{base}/settings", json={"board_prices": {"6mm": -5}}, headers=headers).status_code == 422

    # The next project knows the thin board's price; someone else's does not.
    following = _described_project(client, token)
    assert next(r for r in following["board_prices"] if r["key"] == "6mm")["price"] == 1200
    stranger = _described_project(client, _signup(client, "other-prices@example.com")["token"])
    assert not next(r for r in stranger["board_prices"] if r["key"] == "6mm")["priced"]
