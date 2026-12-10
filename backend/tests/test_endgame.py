from datetime import datetime, timezone
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import endgame as endgame_service
from app.core import database, llm


@pytest.fixture
def endgame_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_endgame.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return TestClient(main.app)


def test_endgame_ssa_claiming_math():
    assert endgame_service.compute_ss_annual_benefit(3000.0, 67) == pytest.approx(36000.0)
    assert endgame_service.compute_ss_annual_benefit(3000.0, 62) == pytest.approx(25200.0)
    assert endgame_service.compute_ss_annual_benefit(3000.0, 70) == pytest.approx(44640.0)
    assert endgame_service.compute_ss_annual_benefit(0.0, 67) == 0.0


def test_endgame_workspace_alpha_sync_rmd_stress_and_scenarios(endgame_client):
    # Seed a stock & holding in Alpha Portfolio so live-sync pulls real value + yield
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, yield_fwd, data_source, last_updated
            ) VALUES ('SCHD', 'SCHD', 'Schwab US Div ETF', 'ETF', 0, 1, 80.0, 0.035, 'test_seed', ?)
            """,
            (now_iso,),
        )
        conn.commit()

    assert (
        endgame_client.post(
            "/api/portfolio/holdings",
            json={"symbol": "SCHD", "shares": 1000.0, "avg_cost": 75.0, "adjust_cash": False},
        ).status_code
        == 200
    )
    assert endgame_client.put("/api/portfolio/cash", json={"cash": 20000.0}).status_code == 200

    # Total Alpha portfolio value = 1000*80 + 20000 = 100,000;
    # Equity div = 2800 + Cash interest (20,000 * 3.25% default APY) = 650 => 3,450 (3.45%)
    ws = endgame_client.get("/api/endgame")
    assert ws.status_code == 200, ws.text
    payload = ws.json()
    alpha_live = payload["projection"]["alpha_live"]
    assert alpha_live["total_value"] == pytest.approx(100000.0)
    assert alpha_live["cash"] == pytest.approx(20000.0)
    assert alpha_live["cash_apy_pct"] == pytest.approx(3.25)
    assert alpha_live["annual_cash_interest"] == pytest.approx(650.0)
    assert alpha_live["annual_dividend"] == pytest.approx(3450.0)
    assert alpha_live["portfolio_yield_pct"] == pytest.approx(3.45, abs=0.05)
    assert "acc_taxable_alpha" in alpha_live["synced_account_ids"]
    assert payload["projection"]["summary"]["taxable_total"] == pytest.approx(100000.0)
    assert payload["projection"]["summary"]["combined_ss_monthly"] > 0

    # Updating Cash APY % updates blended portfolio yield & Endgame live sync
    r_apy = endgame_client.put("/api/portfolio/cash", json={"cash": 20000.0, "cash_apy_pct": 4.5})
    assert r_apy.status_code == 200, r_apy.text
    assert r_apy.json()["annual_cash_interest"] == pytest.approx(900.0)
    assert r_apy.json()["total_annual_income"] == pytest.approx(3700.0)
    ws_apy = endgame_client.get("/api/endgame").json()
    assert ws_apy["projection"]["alpha_live"]["portfolio_yield_pct"] == pytest.approx(3.70, abs=0.05)
    # Restore default 3.25% before downstream scenario assertions
    assert endgame_client.put("/api/portfolio/cash", json={"cash": 20000.0, "cash_apy_pct": 3.25}).status_code == 200

    plan = payload["plan"]
    # Configure plan spanning age 62 -> 92 to test Pre-65 Healthcare, Go-Go/Slow-Go/No-Go, RMDs at 73+, Milestones
    plan["primary_age"] = 62
    plan["primary_retire_age"] = 62
    plan["primary_life_expectancy"] = 90
    plan["spouse_age"] = 61
    plan["spouse_retire_age"] = 62
    plan["spouse_life_expectancy"] = 92
    plan["base_annual_spending"] = 95000.0
    for acc in plan["accounts"]:
        if acc["id"] == "acc_trad_primary":
            acc["balance"] = 1400000.0
    plan["milestones"] = [
        {"id": "ms_roof", "name": "New Roof", "primary_age": 66, "amount": 25000.0, "inflation_adjusted": True},
        {"id": "ms_downsize", "name": "Downsize Windfall", "primary_age": 72, "amount": -120000.0, "inflation_adjusted": True},
    ]
    plan["mc_trials"] = 300
    plan["stress_year1_crash_pct"] = 0.0

    saved = endgame_client.put("/api/endgame/plan", json=plan)
    assert saved.status_code == 200, saved.text
    base_proj = saved.json()["projection"]
    yearly = {r["primary_age"]: r for r in base_proj["yearly"]}

    # Pre-65 healthcare applies at 62, Transition -> Go-Go at 63+, RMDs > 0 at 73+, Slow-Go at 75+, No-Go at 85+
    assert yearly[62]["healthcare_real"] > 0
    assert yearly[63]["phase"] == "Go-Go"
    assert yearly[75]["phase"] == "Slow-Go"
    assert yearly[85]["phase"] == "No-Go"
    assert yearly[72]["rmd_real"] == 0.0
    assert yearly[73]["rmd_real"] > 0.0
    assert yearly[66]["milestones_real"] == pytest.approx(25000.0, rel=0.02)
    assert yearly[72]["milestones_real"] == pytest.approx(-120000.0, rel=0.02)

    # Simulate Year-1 Crash (-30%) and verify median ending wealth drops compared to baseline
    stressed_plan = dict(plan)
    stressed_plan["stress_year1_crash_pct"] = -30.0
    sim_stress = endgame_client.post("/api/endgame/simulate", json=stressed_plan)
    assert sim_stress.status_code == 200, sim_stress.text
    stress_mc = sim_stress.json()["monte_carlo"]
    assert stress_mc["median_ending_real"] < base_proj["monte_carlo"]["median_ending_real"]

    # Scenario Lab CRUD & Compare
    sc_create = endgame_client.post(
        "/api/endgame/scenarios",
        json={"name": "Yr1 Crash", "description": "-30% year-1 shock", "plan": stressed_plan},
    )
    assert sc_create.status_code == 200, sc_create.text
    sc_id = sc_create.json()["id"]

    sc_list = endgame_client.get("/api/endgame/scenarios")
    assert sc_list.status_code == 200
    assert any(s["id"] == sc_id for s in sc_list.json())

    cmp_resp = endgame_client.post(
        "/api/endgame/scenarios/compare",
        json={"scenario_ids": [sc_id], "include_active": True},
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cmp_items = cmp_resp.json()["items"]
    assert len(cmp_items) == 2
    keys = {it["key"] for it in cmp_items}
    assert "active" in keys
    assert f"scenario_{sc_id}" in keys

    del_resp = endgame_client.delete(f"/api/endgame/scenarios/{sc_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True


def test_endgame_ai_review_gemini_local_only_and_cache_invalidation(endgame_client, monkeypatch):
    # Ensure workspace seeded
    assert endgame_client.get("/api/endgame").status_code == 200

    monkeypatch.setattr(endgame_service, "_require_gemini_key", lambda conn: "fake-gemini-key")

    gemini_calls = []
    local_calls = []

    def fake_gemini(api_key, prompt, temperature=0.25, timeout=45):
        gemini_calls.append({"timeout": timeout, "temperature": temperature})
        return {
            "grade": "A-",
            "readiness_verdict": "Strong Position",
            "summary": "Cloud Gemini assessment: solid MFJ trajectory and bucket mix.",
            "strengths": ["Diversified Traditional/Roth/Taxable buckets"],
            "risks": ["Pre-65 healthcare gap before Medicare"],
            "action_plan": ["Consider Roth conversions between 60 and 65"],
        }

    def fake_local(conn, prompt, temperature=0.25, timeout=90):
        local_calls.append({"timeout": timeout, "temperature": temperature})
        return (
            {
                "grade": "B+",
                "readiness_verdict": "On Track",
                "summary": "Local LLM private assessment: balances stay on LAN.",
                "strengths": ["Dual Social Security inflation floor"],
                "risks": ["Sequence risk at age 60"],
                "action_plan": ["Keep 2 years of expenses in HYSA cash buffer"],
            },
            "local:phi-4-mini",
        )

    monkeypatch.setattr(endgame_service, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(endgame_service, "call_local_loaded_json", fake_local)

    # 1. Fresh Gemini call uses >= 120s timeout and returns timestamp + fingerprint
    r1 = endgame_client.post("/api/endgame/ai-review", json={"force_refresh": True, "local_only": False})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["grade"] == "A-"
    assert not d1["model_used"].startswith("local:")
    assert d1["cached"] is False
    assert d1["is_stale"] is False
    assert d1["generated_at"]
    assert d1["plan_fingerprint"]
    assert len(gemini_calls) == 1
    assert gemini_calls[0]["timeout"] >= 120

    # 2. Cached hit on workspace GET returns cached=True, is_stale=False, matching timestamp
    ws_cached = endgame_client.get("/api/endgame").json()
    assert ws_cached["cached_review"] is not None
    assert ws_cached["cached_review"]["grade"] == "A-"
    assert ws_cached["cached_review"]["cached"] is True
    assert ws_cached["cached_review"]["is_stale"] is False
    assert ws_cached["cached_review"]["generated_at"] == d1["generated_at"]

    # 3. Non-forced POST hits cache without calling Gemini again
    r_hit = endgame_client.post("/api/endgame/ai-review", json={"force_refresh": False, "local_only": False})
    assert r_hit.status_code == 200, r_hit.text
    assert r_hit.json()["cached"] is True
    assert r_hit.json()["is_stale"] is False
    assert len(gemini_calls) == 1

    # 4. Private Local LLM (2nd option) also uses >= 120s timeout
    r2 = endgame_client.post("/api/endgame/ai-review", json={"force_refresh": True, "local_only": True})
    assert r2.status_code == 200, r2.text
    assert r2.json()["grade"] == "B+"
    assert r2.json()["model_used"] == "local:phi-4-mini"
    assert r2.json()["cached"] is False
    assert len(local_calls) == 1
    assert local_calls[0]["timeout"] >= 120

    # 5. Saving modified plan preserves cached review and marks it stale
    plan = ws_cached["plan"]
    plan["base_annual_spending"] += 2000.0
    assert endgame_client.put("/api/endgame/plan", json=plan).status_code == 200
    ws_after = endgame_client.get("/api/endgame").json()
    assert ws_after["cached_review"] is not None
    assert ws_after["cached_review"]["cached"] is True
    assert ws_after["cached_review"]["is_stale"] is True
    assert ws_after["cached_review"]["grade"] == "B+"

    # 6. If a forced Gemini refresh times out, the prior cached review remains intact
    def failing_gemini(*args, **kwargs):
        raise ValueError("Gemini API network error: timed out after 150s (model=gemini-4-carbon).")

    monkeypatch.setattr(endgame_service, "call_gemini_json", failing_gemini)
    r_fail = endgame_client.post("/api/endgame/ai-review", json={"force_refresh": True, "local_only": False})
    assert r_fail.status_code == 400
    ws_still = endgame_client.get("/api/endgame").json()
    assert ws_still["cached_review"] is not None
    assert ws_still["cached_review"]["grade"] == "B+"
    assert ws_still["cached_review"]["is_stale"] is True


def test_endgame_dual_fixed_pensions_cola_survivor_and_tax(endgame_client):
    ws = endgame_client.get("/api/endgame").json()
    plan = ws["plan"]

    # Configure couple at ages 60/58 retiring at 62 with fixed-benefit pensions at age 62 (0% COLA, 50% J&S survivor)
    plan["primary_age"] = 60
    plan["primary_retire_age"] = 62
    plan["primary_life_expectancy"] = 75
    plan["spouse_age"] = 58
    plan["spouse_retire_age"] = 62
    plan["spouse_life_expectancy"] = 85
    plan["inflation_pct"] = 3.0
    plan["primary_ss_fra_monthly"] = 0.0
    plan["spouse_ss_fra_monthly"] = 0.0
    plan["primary_pension_monthly"] = 3000.0   # $36,000/yr at p_age 62+
    plan["primary_pension_start_age"] = 62
    plan["primary_pension_cola_pct"] = 0.0
    plan["primary_pension_survivor_pct"] = 50.0
    plan["spouse_pension_monthly"] = 2000.0    # $24,000/yr at s_age 62+ (p_age 64+)
    plan["spouse_pension_start_age"] = 62
    plan["spouse_pension_cola_pct"] = 0.0
    plan["spouse_pension_survivor_pct"] = 50.0
    plan["mc_trials"] = 250

    no_pen_plan = dict(plan)
    no_pen_plan["primary_pension_monthly"] = 0.0
    no_pen_plan["spouse_pension_monthly"] = 0.0

    r_pen = endgame_client.post("/api/endgame/simulate", json=plan)
    assert r_pen.status_code == 200, r_pen.text
    proj = r_pen.json()

    r_no = endgame_client.post("/api/endgame/simulate", json=no_pen_plan)
    assert r_no.status_code == 200, r_no.text
    proj_no = r_no.json()

    s = proj["summary"]
    assert s["primary_pension_annual"] == pytest.approx(36000.0)
    assert s["spouse_pension_annual"] == pytest.approx(24000.0)
    assert s["combined_pension_monthly"] == pytest.approx(5000.0)
    assert s["combined_pension_annual"] == pytest.approx(60000.0)
    assert s["fi_number_net_of_ss"] < proj_no["summary"]["fi_number_net_of_ss"]

    by_age = {r["primary_age"]: r for r in proj["yearly"]}
    # Age 61 (s_age 59): neither pension has started
    assert by_age[61]["pension_income_nominal"] == 0.0
    # Age 62 (s_age 60): Primary pension starts ($36,000 nominal)
    assert by_age[62]["pension_income_nominal"] == pytest.approx(36000.0)
    # Age 64 (s_age 62): Both pensions active ($60,000 nominal fixed)
    assert by_age[64]["pension_income_nominal"] == pytest.approx(60000.0)
    # Fixed 0% COLA: nominal remains $60k at age 70 while real declines with 3% inflation
    assert by_age[70]["pension_income_nominal"] == pytest.approx(60000.0)
    assert by_age[70]["pension_income_real"] < by_age[64]["pension_income_real"]
    # Survivor check at age 77 (Primary passed at 75, Spouse still alive at 75): 50% of Primary ($18k) + 100% of Spouse ($24k) = $42k
    assert by_age[77]["pension_income_nominal"] == pytest.approx(42000.0)
    # Pensions offset portfolio withdrawals & increase lifetime ordinary taxes vs no-pension plan
    assert by_age[66]["portfolio_withdrawal_real"] < {
        r["primary_age"]: r for r in proj_no["yearly"]
    }[66]["portfolio_withdrawal_real"]
    assert s["lifetime_taxes_real"] > proj_no["summary"]["lifetime_taxes_real"]


def test_endgame_primary_home_downsize_section121_and_upsize(endgame_client):
    ws = endgame_client.get("/api/endgame").json()
    base_plan = ws["plan"]
    base_plan["primary_age"] = 60
    base_plan["primary_retire_age"] = 60
    base_plan["primary_life_expectancy"] = 90
    base_plan["spouse_age"] = 59
    base_plan["spouse_retire_age"] = 60
    base_plan["spouse_life_expectancy"] = 90
    base_plan["mc_trials"] = 250

    # Primary home: $1,200,000 value, $400,000 cost basis, $200,000 mortgage @ 4% (10 yrs left), 3% appreciation
    base_plan["home_current_value"] = 1200000.0
    base_plan["home_cost_basis"] = 400000.0
    base_plan["home_mortgage_balance"] = 200000.0
    base_plan["home_mortgage_rate_pct"] = 4.0
    base_plan["home_mortgage_years_left"] = 10
    base_plan["home_appreciation_pct"] = 3.0

    # Baseline without downsizing
    no_move = dict(base_plan)
    no_move["home_downsize_enabled"] = False
    r_no = endgame_client.post("/api/endgame/simulate", json=no_move)
    assert r_no.status_code == 200, r_no.text
    proj_no = r_no.json()

    # Downsize at age 65 into a $500,000 (today's $) condo, saving $6,000/yr after move
    downsize = dict(base_plan)
    downsize["home_downsize_enabled"] = True
    downsize["home_downsize_age"] = 65
    downsize["home_replacement_price_today"] = 500000.0
    downsize["home_selling_cost_pct"] = 6.0
    downsize["home_buy_closing_cost_pct"] = 2.0
    downsize["home_annual_expense_delta_today"] = -6000.0

    r_ds = endgame_client.post("/api/endgame/simulate", json=downsize)
    assert r_ds.status_code == 200, r_ds.text
    proj_ds = r_ds.json()

    ds_sum = proj_ds["summary"]
    assert ds_sum["current_home_equity"] == pytest.approx(1000000.0)
    # Unlocked proceeds > 0 and Section 121 MFJ $500k exclusion taxes only gain above $500k
    assert ds_sum["downsize_net_proceeds_real"] > 350000.0
    assert ds_sum["downsize_taxable_gain_real"] > 0.0

    ds_rows = {r["primary_age"]: r for r in proj_ds["yearly"]}
    no_rows = {r["primary_age"]: r for r in proj_no["yearly"]}

    # Prior to move, mortgage amortizes so home equity rises
    assert ds_rows[62]["home_equity_nominal"] > 1000000.0
    # At age 65 move year: taxable bucket absorbs net unlocked equity & home_cash_event_real > 0
    assert ds_rows[65]["home_cash_event_real"] > 350000.0
    assert ds_rows[65]["taxable_end_real"] > no_rows[65]["taxable_end_real"] + 250000.0
    # Ongoing -$6k/yr expense savings reduces living spending post-move
    assert ds_rows[66]["spending_real"] < no_rows[66]["spending_real"]
    # Monte Carlo median ending investable wealth increases meaningfully vs keeping equity locked in house
    assert proj_ds["monte_carlo"]["median_ending_real"] > proj_no["monte_carlo"]["median_ending_real"]

    # Upsize / expensive cash move draws from portfolio cleanly
    upsize = dict(downsize)
    upsize["home_replacement_price_today"] = 1800000.0
    upsize["home_annual_expense_delta_today"] = 0.0
    r_up = endgame_client.post("/api/endgame/simulate", json=upsize)
    assert r_up.status_code == 200, r_up.text
    up_proj = r_up.json()
    assert up_proj["summary"]["downsize_net_proceeds_real"] < -400000.0
    assert up_proj["yearly"][5]["home_cash_event_real"] < -400000.0


def test_endgame_roth_irmaa_guardrails_ss_matrix_and_historical_regimes(endgame_client):
    ws = endgame_client.get("/api/endgame").json()
    base = ws["plan"]
    base["primary_age"] = 62
    base["primary_retire_age"] = 62
    base["primary_life_expectancy"] = 90
    base["spouse_age"] = 61
    base["spouse_retire_age"] = 62
    base["spouse_life_expectancy"] = 92
    base["primary_pension_monthly"] = 3000.0
    base["spouse_pension_monthly"] = 2000.0
    for acc in base["accounts"]:
        if acc["id"] == "acc_trad_primary":
            acc["balance"] = 1800000.0
    base["mc_trials"] = 250

    # 1. Baseline (no Roth conversion) vs Fill 22% Roth conversion
    base["roth_conversion_bracket_pct"] = 0.0
    r_no_conv = endgame_client.post("/api/endgame/simulate", json=base)
    assert r_no_conv.status_code == 200, r_no_conv.text
    p_no_conv = r_no_conv.json()

    with_conv = dict(base)
    with_conv["roth_conversion_bracket_pct"] = 22.0
    with_conv["roth_conversion_end_age"] = 72
    r_conv = endgame_client.post("/api/endgame/simulate", json=with_conv)
    assert r_conv.status_code == 200, r_conv.text
    p_conv = r_conv.json()

    assert p_conv["summary"]["lifetime_roth_converted_real"] > 100000.0
    no_rows = {r["primary_age"]: r for r in p_no_conv["yearly"]}
    conv_rows = {r["primary_age"]: r for r in p_conv["yearly"]}
    assert conv_rows[66]["roth_conversion_real"] > 0.0
    assert conv_rows[75]["rmd_real"] < no_rows[75]["rmd_real"]

    # 2. High MAGI plan triggers Medicare IRMAA surcharge at 65+
    high_magi = dict(with_conv)
    high_magi["roth_conversion_bracket_pct"] = 32.0
    high_magi["primary_pension_monthly"] = 6000.0
    r_irmaa = endgame_client.post("/api/endgame/simulate", json=high_magi)
    assert r_irmaa.status_code == 200, r_irmaa.text
    p_irmaa = r_irmaa.json()
    assert p_irmaa["summary"]["irmaa_breach_years"] > 0
    assert p_irmaa["summary"]["lifetime_irmaa_real"] > 0.0
    assert any(r["irmaa_tier"] >= 1 for r in p_irmaa["yearly"])

    # 3. Dynamic Spending Guardrails improve stressed plan success rate
    tight = dict(base)
    tight["base_annual_spending"] = 185000.0
    tight["return_volatility_pct"] = 16.0
    tight["guardrails_enabled"] = False
    r_rigid = endgame_client.post("/api/endgame/simulate", json=tight)
    assert r_rigid.status_code == 200
    tight_gr = dict(tight)
    tight_gr["guardrails_enabled"] = True
    tight_gr["guardrails_cut_pct"] = 15.0
    r_gr = endgame_client.post("/api/endgame/simulate", json=tight_gr)
    assert r_gr.status_code == 200
    assert (
        r_gr.json()["monte_carlo"]["success_rate_pct"]
        >= r_rigid.json()["monte_carlo"]["success_rate_pct"]
    )

    # 4. Historical stress regimes run cleanly and reduce real outcomes
    stress_base = dict(base)
    stress_base["primary_age"] = 61
    stress_base["primary_retire_age"] = 62
    res_stress_ref = endgame_client.post("/api/endgame/simulate", json=stress_base)
    assert res_stress_ref.status_code == 200, res_stress_ref.text
    ref_mc = res_stress_ref.json()["monte_carlo"]
    ref_retire_band = next(b for b in ref_mc["bands"] if b["primary_age"] == 62)

    for reg in ("stagflation_1966", "dotcom_2000", "gfc_2008"):
        st = dict(stress_base)
        st["stress_regime"] = reg
        res_reg = endgame_client.post("/api/endgame/simulate", json=st)
        assert res_reg.status_code == 200, res_reg.text
        reg_mc = res_reg.json()["monte_carlo"]
        if reg == "gfc_2008":
            # GFC shocks Year-1 (-37% crash) sharply before the 4-year rebound
            gfc_band = next(b for b in reg_mc["bands"] if b["primary_age"] == 62)
            assert gfc_band["p50_real"] < ref_retire_band["p50_real"]
        else:
            assert reg_mc["median_ending_real"] < ref_mc["median_ending_real"]

    # 5. Dual SS Breakeven & Survivor Matrix
    matrix = p_no_conv["ss_matrix"]
    assert len(matrix) >= 6
    by_label = {m["label"]: m for m in matrix}
    assert by_label["67 / 67"]["is_active"] is True
    assert by_label["70 / 70"]["survivor_monthly_floor"] > by_label["62 / 62"]["survivor_monthly_floor"]
    assert by_label["70 / 70"]["breakeven_age_vs_62"] is not None


def test_gemini_reasoning_model_enforces_long_read_timeout(monkeypatch):
    captured = {}

    class DummyResp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["timeout"] = timeout
        return DummyResp()

    monkeypatch.setattr(llm.requests, "post", fake_post)
    llm._post_gemini_raw(
        api_key="test-key",
        payload_body={"contents": [{"parts": [{"text": "hi"}]}]},
        timeout=45,
        model="gemini-4-carbon",
    )
    assert isinstance(captured["timeout"], tuple)
    assert captured["timeout"][0] == 20
    assert captured["timeout"][1] >= 150




