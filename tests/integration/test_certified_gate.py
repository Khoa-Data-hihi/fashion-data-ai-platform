"""The certification gate: default calls (no require_certified override) serve `certified` metrics and refuse `draft`.

Part 1 uses a temp copy of semantic/ (FDP_SEMANTIC_DIR-style override) where one metric is forced certified and one
draft, so it holds whatever the real statuses are. Part 2 checks the real semantic/sales/metrics.yml: every metric
marked certified must be served by default, every draft one refused.
"""
from __future__ import annotations

import dataclasses
import re
import shutil

import pytest
import yaml
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

REFUSAL = r"(?i)draft|not certified"
REAL_METRICS = yaml.safe_load((SETTINGS.repo_root / "semantic" / "sales" / "metrics.yml").read_text(encoding="utf-8"))["metrics"]
DAILY_ADDITIVE = {"sales", "units", "lines"}


def set_status(text: str, metric: str, status: str) -> str:
    """Replace the `status:` line inside one metric block of metrics.yml text."""
    pattern = re.compile(rf"(?ms)(^  {re.escape(metric)}:\n.*?^    status: )\w+")
    new, n = pattern.subn(rf"\g<1>{status}", text, count=1)
    assert n == 1, f"metric block {metric} not found"
    return new


def make_ctx(settings):
    ctx = T.build_context(settings)
    return ctx


@pytest.fixture(scope="module")
def default_settings():
    # default behaviour of the server: certified only, whatever the developer's .env says about the override
    return dataclasses.replace(SETTINGS, require_certified=True)


@pytest.fixture(scope="module")
def temp_ctx(tmp_path_factory, default_settings):
    sem = tmp_path_factory.mktemp("semantic_copy") / "semantic"
    shutil.copytree(SETTINGS.repo_root / "semantic", sem)
    f = sem / "sales" / "metrics.yml"
    text = f.read_text(encoding="utf-8")
    text = set_status(set_status(text, "sales", "certified"), "units", "draft")
    f.write_text(text, encoding="utf-8")
    ctx = make_ctx(dataclasses.replace(default_settings, semantic_override=sem))
    yield ctx
    ctx.db.close()


@pytest.fixture(scope="module")
def real_ctx(default_settings):
    ctx = make_ctx(default_settings)
    yield ctx
    ctx.db.close()


def test_default_call_serves_certified_metric_from_temp_copy(temp_ctx):
    r = T.query_metrics(["sales"], "ltd", ctx=temp_ctx)          # no require_certified override
    assert r["row_count"] == 1 and r["metrics"][0]["status"] == "certified"
    assert not any("not certified" in n for n in r["notes"])


def test_default_call_refuses_draft_metric_from_temp_copy(temp_ctx):
    with pytest.raises(T.FdpError, match=REFUSAL):
        T.query_metrics(["units"], "ltd", ctx=temp_ctx)
    with pytest.raises(T.FdpError, match=REFUSAL):
        T.query_daily(["units"], "2020-03-02", "2020-03-08", "week", ctx=temp_ctx)


def test_default_call_refuses_mixed_request(temp_ctx):
    with pytest.raises(T.FdpError, match=REFUSAL):
        T.query_metrics(["sales", "units"], "ltd", ctx=temp_ctx)


def test_override_still_serves_draft_in_temp_copy(temp_ctx):
    r = T.query_metrics(["units"], "ltd", ctx=temp_ctx, require_certified=False)
    assert r["metrics"][0]["status"] == "draft" and any("not certified" in n for n in r["notes"])


@pytest.mark.parametrize("metric", sorted(REAL_METRICS))
def test_real_status_is_enforced_by_default(metric, real_ctx):
    spec = REAL_METRICS[metric]
    daily = metric in DAILY_ADDITIVE and spec.get("daily_only")
    def call():
        if daily:
            return T.query_daily([metric], "2020-03-02", "2020-03-08", "week", ctx=real_ctx)
        return T.query_metrics([metric], "ltd", ctx=real_ctx)
    if spec["status"] == "certified":
        r = call()
        assert r["row_count"] >= 1 and r["metrics"][0]["status"] == "certified"
    else:
        with pytest.raises(T.FdpError, match=REFUSAL):
            call()


def _domain_metrics(domain: str) -> dict:
    return yaml.safe_load((SETTINGS.repo_root / "semantic" / domain / "metrics.yml").read_text(encoding="utf-8"))["metrics"]


@pytest.mark.parametrize("domain", ["customer", "product"])
def test_real_status_is_enforced_by_default_customer_product(domain, real_ctx):
    """Phase 4: the customer and product metrics are certified by their golden questions; the default call serves them
    and would refuse any metric that went back to draft."""
    for metric, spec in _domain_metrics(domain).items():
        if spec["status"] == "certified":
            r = T.query_metrics([metric], "ltd", domain=domain, ctx=real_ctx)
            assert r["row_count"] >= 1 and r["metrics"][0]["status"] == "certified", metric
        else:
            with pytest.raises(T.FdpError, match=REFUSAL):
                T.query_metrics([metric], "ltd", domain=domain, ctx=real_ctx)
