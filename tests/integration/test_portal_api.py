"""Portal API against the read-only sample warehouse: every endpoint answers, envelopes are complete, no full customer id
leaves the server, injection-ish input is refused, and each endpoint answers in under 2 seconds."""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fdp_mcp import tools
from fdp_mcp.env import find_repo_root

from apps.portal import ask_ai, caveats
from apps.portal.main import create_app

pytestmark = pytest.mark.integration
ROOT = find_repo_root()
HEX64 = re.compile(r"[0-9a-fA-F]{64}")
BUDGET_S = 2.0
TIMINGS: dict[str, float] = {}

GET_ENDPOINTS = [
    "/api/status",
    "/api/overview",
    "/api/metrics",
    "/api/trends?metric=sales&grain=week&start=2020-03-02&end=2020-09-22",
    "/api/trends?metric=online_share&grain=month&start=2019-01-01&end=2020-09-22&dim=age_band",
    "/api/customers/segments",
    "/api/customers/cohort",
    "/api/products/concentration",
    "/api/products/lifecycle",
    "/api/products/top?period_type=week&limit=5",
    "/api/products/top?period_type=month&period=2020-08&limit=25",
    "/api/products/search?q=black%20dress&k=5",
    "/api/products/similar/0171186002?k=5",
    "/api/reco/overview",
    "/api/reco/customers",
    "/api/platform",
    "/api/catalog",
    "/api/catalog/lineage/sales/online_share",
    "/api/catalog/lineage/product/top1pct_concentration",
    "/api/questions/trees",
    "/api/questions/run?tree=why_sales_changed",
    "/api/questions/run?tree=why_online_share_changed&period_type=month",
    "/api/reports",
    "/api/alerts",
    "/api/alerts?as_of=2020-08-31",
]


@pytest.fixture(scope="module")
def client():
    if not (ROOT / "warehouse" / "db" / "fdp_sample.duckdb").is_file():
        pytest.skip("the sample warehouse is not built")
    tools.set_context(None)
    c = TestClient(create_app())
    c.get("/api/status")
    c.get("/api/products/search?q=dress&k=1")                      # warm the embedding model (the app does it at start-up)
    return c


def timed(client, url):
    t0 = time.perf_counter()
    r = client.get(url)
    TIMINGS[url] = time.perf_counter() - t0
    return r


@pytest.mark.parametrize("url", GET_ENDPOINTS)
def test_get_endpoint_answers_with_envelope_and_no_full_id(client, url):
    r = timed(client, url)
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert set(body) == {"data", "meta"}
    m = body["meta"]
    assert m["data_through"] == "2020-09-22" and m["as_of_date"] == "2020-09-22" and m["target"] == "sample"
    assert m["synthetic"] is True and isinstance(m["caveats"], list)
    assert not HEX64.search(r.text), f"{url} returned a full 64-hex id"
    assert TIMINGS[url] < BUDGET_S, f"{url} took {TIMINGS[url]:.2f}s"


def test_overview_numbers_match_the_marts(client):
    d = client.get("/api/overview").json()["data"]
    ids = [k["id"] for k in d["kpis"]]
    assert ids == ["sales", "units", "visits", "active_customers", "online_share"]
    sales = d["kpis"][0]
    assert sales["period"] == "2020-W38" and sales["previous_period"] == "2020-W37" and sales["status"] == "certified"
    direct = tools.query_metrics(["sales"], "week", ["2020-W38", "2020-W37"])["data"]
    by = {r["period"]: r["metrics"]["sales"] for r in direct}
    assert sales["value"] == by["2020-W38"] and sales["previous"] == by["2020-W37"]
    assert d["kpis"][-1]["note"] == caveats.CATALOGUE["BR05"]                 # plain BR05 sentence
    assert len(d["sales_series"]["points"]) == 26 and d["sales_series"]["points"][-1]["period"] == "2020-W38"
    assert "2020-09-22" in d["freshness"]["statement"]


def test_customer_flow_uses_short_ids_only(client):
    sample = client.get("/api/reco/customers").json()["data"]["customers"]
    assert len(sample) == 12 and all(len(c["customer"]) == 8 for c in sample)
    assert sample == client.get("/api/reco/customers").json()["data"]["customers"]              # deterministic
    r = timed(client, f"/api/reco/customer/{sample[0]['customer']}")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["customer"] == sample[0]["customer"] and len(d["recommendations"]["items"]) == 12
    assert all(len(i["article_id"]) == 10 for i in d["recommendations"]["items"]) and not HEX64.search(r.text)
    assert TIMINGS[f"/api/reco/customer/{sample[0]['customer']}"] < BUDGET_S
    assert client.get("/api/reco/customer/00000000").status_code == 404
    assert client.get("/api/reco/customer/abc").status_code == 400
    assert client.get("/api/reco/customer/%27%20OR%201=1--").status_code == 400
    assert client.get("/api/reco/customer/" + "a" * 64).status_code == 400


def test_trend_refusals_and_injection_are_400(client):
    base = "/api/trends?grain=week&start=2020-03-02&end=2020-09-22&metric="
    assert client.get(base + "nonexistent_metric").status_code == 400
    assert client.get(base + "sales%3B%20DROP%20TABLE%20x").status_code == 400
    assert client.get(base + "sales&dim=age_band%27--").status_code == 400
    assert client.get(base + "sales&grain=hour").status_code == 400
    assert client.get("/api/products/top?period=2020-08%27%20OR%20%271%27=%271").status_code == 400
    assert client.get("/api/products/search?q=x&colour_group=Black%27%3B--").status_code == 400
    assert client.get("/api/alerts?as_of=2021-01-01").status_code == 400
    r = client.get(base + "nonexistent_metric")
    assert "Unknown metric" in r.json()["error"]["message"]


def test_products_and_search_shapes(client):
    top = client.get("/api/products/top?period_type=ltd&limit=3").json()["data"]
    assert [a["rank"] for a in top["articles"]] == [1, 2, 3] and all(len(a["article_id"]) == 10 for a in top["articles"])
    assert top["articles"][0]["sales"] >= top["articles"][1]["sales"]
    s = client.get("/api/products/search?q=black%20dress&index_group=Ladieswear&k=3").json()["data"]
    assert len(s["results"]) == 3 and all(r["index_group"] == "Ladieswear" for r in s["results"])
    aid = s["results"][0]["article_id"]
    sim = client.get(f"/api/products/similar/{aid}?k=4").json()["data"]
    assert sim["article_id"] == aid and aid not in [r["article_id"] for r in sim["results"]]
    assert client.get("/api/products/similar/9999999999").status_code == 404


def test_cohort_and_lifecycle_and_concentration(client):
    c = client.get("/api/customers/cohort").json()["data"]
    first = c["cohorts"][0]
    assert first["cells"][0]["retention"] == 1.0 and all(0 <= x["retention"] <= 1 for x in first["cells"])
    assert c["cohorts"][-1]["is_partial"] is True
    lc = client.get("/api/products/lifecycle?max_weeks=12").json()["data"]
    assert len(lc["index_groups"]) == 5 and max(p["weeks_since_launch"] for g in lc["index_groups"] for p in g["points"]) <= 12
    conc = client.get("/api/products/concentration").json()["data"]["series"]
    assert conc[-1]["is_partial"] is True and 0 < conc[0]["top1pct_concentration"] < 1


def test_reco_overview_shape(client):
    d = client.get("/api/reco/overview").json()["data"]
    models = {m["model"]: m["metrics"] for m in d["models"]}
    assert set(models) == {"popularity", "age_band_popularity", "repurchase", "bought_together", "blend"}
    assert models["popularity"]["lift_vs_popularity_map"] == 1.0 and models["blend"]["customers_evaluated"] > 0
    assert d["evaluation"]["cutoff_date"] == "2020-09-15" and d["a10"]["status"] == "ok" and "synthetic" in d["caveat"].lower()
    assert {b["id"] for b in d["breakdowns"]} == {"age_band", "activity_level", "customer_type"}


def test_platform_and_catalog_content(client):
    p = client.get("/api/platform").json()["data"]
    assert p["lineage"]["counts"]["gold"] > 10 and p["lineage"]["edges"]
    assert p["tests"]["tests"]["total"] > 100 and p["tests"]["failing_count"] == 0
    assert p["definitions"]["coverage_pct"] == 100.0 and p["data_manifest"]["files"][0]["hash_prefix"]
    assert len(p["data_manifest"]["files"][0]["hash_prefix"]) == 12
    assert p["golden_questions"]["total"] > 50 and len(p["tools"]) == 20 and p["index"]["present"] is True
    cat = client.get("/api/catalog").json()["data"]
    assert len(cat["rules"]) >= 10 and any(r["id"] == "BR05" and r["confirmed"] is False for r in cat["rules"])
    lin = client.get("/api/catalog/lineage/sales/online_share").json()["data"]
    assert any(s["source"] and s["source"]["file"] == "transactions.parquet" for s in lin["silver_columns"])
    assert client.get("/api/catalog/lineage/sales/nope").status_code == 404


def test_question_board_runs_every_runnable_tree(client):
    trees = client.get("/api/questions/trees").json()["data"]["trees"]
    ran = 0
    for t in trees:
        r = client.get(f"/api/questions/run?tree={t['id']}")
        if not t["runnable"]:
            assert r.status_code == 400
            continue
        assert r.status_code == 200, (t["id"], r.text[:300])
        d = r.json()["data"]
        # a tree can legitimately return no branch (assortment concentration: its parts are not additive): then every
        # dimension must be listed in skipped_dimensions with a reason
        assert d["branches"] or d["skipped_dimensions"], t["id"]
        assert all("top_drivers" in b for b in d["branches"]) and d["total_change"]["abs"] is not None
        ran += 1
    assert ran >= 4


def test_reports_list_detail_and_review_gate(client, tmp_path, monkeypatch):
    rows = client.get("/api/reports").json()["data"]["reports"]
    assert rows and all("precheck" in r for r in rows)
    r = timed(client, f"/api/reports/{rows[0]['file']}")
    assert r.status_code == 200 and r.json()["data"]["precheck"]["reran"] is True and r.json()["data"]["body"]
    assert client.post(f"/api/reports/{rows[0]['file']}/review", json={"reviewer": "Jane Doe"}).status_code == 403
    # a real review on a COPY of the reports folder: the repository's reports are never modified
    copy = tmp_path / "reports"
    shutil.copytree(ROOT / "docs" / "reports", copy)
    monkeypatch.setenv("FDP_REPORTS_DIR", str(copy))
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "1")
    name = next(p.name for p in sorted(Path(copy).glob("*.md")) if p.name.lower() != "readme.md")
    ok = client.post(f"/api/reports/{name}/review", json={"reviewer": "Jane Doe"})
    assert ok.status_code == 200 and ok.json()["data"]["status"] == "reviewed", ok.text
    assert "status: draft" in (ROOT / "docs" / "reports" / name).read_text(encoding="utf-8")


def test_ask_is_hidden_without_a_key(client, monkeypatch):
    if ask_ai.ask_status()["configured"]:
        pytest.skip("Ask AI is configured here")
    r = client.post("/api/ask", json={"question": "hello"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "ask_not_configured"
    assert client.get("/api/status").json()["data"]["ask_ai"]["configured"] is False


def test_static_front_end_and_unknown_api_path(client):
    assert client.get("/").status_code == 200
    assert client.get("/css/tokens.css").status_code == 200
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_zz_report_slowest_endpoints(capsys):
    top = sorted(TIMINGS.items(), key=lambda kv: -kv[1])[:5]
    with capsys.disabled():
        print("\nslowest portal endpoints (s):", [(u, round(t, 3)) for u, t in top])
    assert all(t < BUDGET_S for _, t in top)
