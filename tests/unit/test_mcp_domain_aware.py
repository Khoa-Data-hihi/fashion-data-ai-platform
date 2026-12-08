"""Domain-aware RCA tree selection and A5 de-duplication (synthetic specs, no database)."""
import pytest
from fdp_mcp.alerts import dedupe_scan_plan
from fdp_mcp.analysis import pick_tree
from fdp_mcp.registry import Dimension, Metric, QuestionTree, Spec
from fdp_mcp.sql_builders import QueryError


def _spec(domain, dims, metrics):
    return Spec(domain=domain, tables={},
                dimensions={d: Dimension(id=d, column=d) for d in dims},
                metrics={m: Metric(id=m, kind="period_base", column=m, status=st) for m, st in metrics.items()})


def _tree(tid, root, dims):
    return QuestionTree(id=tid, question="q", root_metric=root, branches=[{"by": d} for d in dims])


TREES = {"t_sales": _tree("t_sales", "sales", ["sales_channel", "index_group"]),
         "t_other": _tree("t_other", "sales", ["index_group"])}


def test_tree_with_foreign_dimension_is_skipped():
    product = _spec("product", ["index_group"], {"sales": "certified"})
    # t_sales needs sales_channel, which product lacks: the next fitting tree is chosen
    assert pick_tree(TREES, product, product.metrics["sales"], None).id == "t_other"


def test_no_fitting_tree_returns_none_for_fallback():
    cust = _spec("customer", ["age_band"], {"sales": "certified"})
    assert pick_tree(TREES, cust, cust.metrics["sales"], None) is None


def test_first_matching_tree_in_own_domain():
    sales = _spec("sales", ["sales_channel", "index_group"], {"sales": "certified"})
    assert pick_tree(TREES, sales, sales.metrics["sales"], None).id == "t_sales"


def test_root_metric_must_match():
    s = _spec("sales", ["sales_channel", "index_group"], {"units": "certified"})
    assert pick_tree(TREES, s, s.metrics["units"], None) is None


def test_explicit_tree_wins_and_is_validated():
    product = _spec("product", ["index_group"], {"sales": "certified", "units": "certified"})
    assert pick_tree(TREES, product, product.metrics["sales"], "t_sales").id == "t_sales"
    with pytest.raises(QueryError):
        pick_tree(TREES, product, product.metrics["units"], "t_sales")
    with pytest.raises(QueryError):
        pick_tree(TREES, product, product.metrics["sales"], "nope")


def _specs():
    return {"sales": _spec("sales", ["a", "b", "c"], {"sales": "certified", "units": "certified", "visits": "certified"}),
            "customer": _spec("customer", ["a", "b"], {"active_customers": "certified", "new_customers": "certified"}),
            "product": _spec("product", ["a", "b", "c", "d"],
                             {"sales": "certified", "units": "draft", "new_articles": "certified"})}


WANTED = {"sales": ("sales", "units", "visits"), "customer": ("active_customers", "new_customers"),
          "product": ("sales", "units", "new_articles")}


def test_dedupe_prefers_sales_even_when_other_domain_has_more_dimensions():
    plan = {s.domain: ids for s, ids in dedupe_scan_plan(_specs(), WANTED, certified_only=False)}
    assert plan["sales"] == ["sales", "units", "visits"]
    assert plan["product"] == ["new_articles"]            # sales/units collapsed into the sales domain
    assert plan["customer"] == ["active_customers", "new_customers"]


def test_dedupe_without_sales_picks_richest_dimensions():
    specs = _specs()
    specs["customer"].metrics["units"] = Metric(id="units", kind="period_base", column="units", status="certified")
    plan = {s.domain: ids for s, ids in dedupe_scan_plan(specs, {"customer": ("units",), "product": ("units",)}, False)}
    assert plan == {"customer": [], "product": ["units"]}   # product has 4 dimensions, customer 2


def test_dedupe_respects_certified_only():
    plan = {s.domain: ids for s, ids in dedupe_scan_plan(_specs(), WANTED, certified_only=True)}
    all_ids = [m for ids in plan.values() for m in ids]
    assert len(all_ids) == len(set(all_ids))
    assert plan["product"] == ["new_articles"]
