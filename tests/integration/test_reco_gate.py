"""Phase 5 certification gate for the reco domain and alert A10, against the REAL semantic/reco/metrics.yml.

Default mode (no require_certified override) serves `certified` metrics and refuses `draft` ones. While the reco metrics
were draft, A10 was `skipped` in default mode; after certification (2026-12-07, golden questions in evals/reco/) A10 must
run. The temp-copy case (map_at_12 forced to draft -> A10 skipped) lives in evals/reco_tools/golden_questions.yml.
"""
from __future__ import annotations

import pytest
import yaml
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

REAL = yaml.safe_load((SETTINGS.repo_root / "semantic" / "reco" / "metrics.yml").read_text(encoding="utf-8"))["metrics"]
REFUSAL = r"(?i)draft|not certified"


@pytest.fixture(scope="module")
def real_ctx():
    c = T.build_context(SETTINGS)          # default mode: certified-only unless FDP_REQUIRE_CERTIFIED says otherwise
    yield c
    c.db.close()


@pytest.mark.parametrize("metric", sorted(REAL))
def test_reco_metric_status_is_enforced_by_default(metric, real_ctx):
    if not real_ctx.certified_only(None):
        pytest.skip("FDP_REQUIRE_CERTIFIED is off in this environment")
    if REAL[metric]["status"] == "certified":
        r = T.query_metrics([metric], "validation_window", domain="reco", ctx=real_ctx)
        assert r["row_count"] == 5 and r["metrics"][0]["status"] == "certified"
    else:
        with pytest.raises(T.FdpError, match=REFUSAL):
            T.query_metrics([metric], "validation_window", domain="reco", ctx=real_ctx)


def test_a10_runs_in_default_mode_after_certification(real_ctx):
    """map_at_12 is certified, so A10 is evaluated (status ok) instead of skipped, and it reports the latest run."""
    if not real_ctx.certified_only(None):
        pytest.skip("FDP_REQUIRE_CERTIFIED is off in this environment")
    assert REAL["map_at_12"]["status"] == "certified", "A10 gate test expects certified reco metrics; re-certify or update"
    rule = T.list_alerts(ctx=real_ctx)["rules"]["A10"]
    assert rule["status"] == "ok", rule
    assert rule["run_id"].startswith("eval_") and isinstance(rule["fired"], bool)
    assert rule["segments_below_popularity"] == len(rule["evidence"])
