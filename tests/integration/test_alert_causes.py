"""Alert causes must come from analyze_rca for every domain that raises an alert (as of the closure week).

Regression guard for a fixed defect: analyze_rca used to apply SALES trees/dimensions (sales_channel) to the customer and
product domains. RCA is now domain-aware and A5 reports each business metric once.
"""
import pytest
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)


@pytest.fixture(scope="module")
def ctx():
    c = T.build_context(SETTINGS)
    yield c
    c.db.close()


def test_sales_domain_alert_causes_come_from_rca(ctx):
    out = T.list_alerts("2020-04-05", ctx=ctx, require_certified=False)
    for a in out["alerts"]:
        if a["rule"] == "A5" and a["evidence"]["domain"] == "sales":
            assert "could not run" not in a["cause"], a["id"]


def test_every_alert_cause_has_real_drivers(ctx):
    out = T.list_alerts("2020-04-05", ctx=ctx, require_certified=False)
    checked = [a for a in out["alerts"] if a["rule"] in ("A5", "A9")]
    assert checked, "expected A5/A9 alerts at as_of=2020-04-05"
    for a in checked:
        assert "could not run" not in a["cause"] and "no RCA dimensions" not in a["cause"], a["id"]
        assert a["evidence"]["top_drivers"], f"{a['id']} has no drivers"


def test_a5_reports_each_metric_once(ctx):
    out = T.list_alerts("2020-04-05", ctx=ctx, require_certified=False)
    keys = [(a["evidence"]["metric"], a["evidence"]["period"]) for a in out["alerts"] if a["rule"] == "A5"]
    assert len(keys) == len(set(keys)), keys
