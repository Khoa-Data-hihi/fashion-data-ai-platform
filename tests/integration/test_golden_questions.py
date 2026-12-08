"""Golden questions (evals/<domain>/golden_questions.yml) against a built warehouse.

Each question calls the tool FUNCTION directly (require_certified=False, so draft metrics can be proven before they
are certified) and compares the answer with `check_sql`, which is written from the silver tables and run on the
same DuckDB file. Expected values are computed here at test time; nothing is stored. Only aggregates are compared.

Comparison: key columns of check_sql (every column that is not a metric id) identify the row; metric columns are
compared with relative `tolerance` (default 1e-9) plus the tool's documented output rounding (money sums are rounded
to 4 decimals, ratios to 8 decimals); integer counts must match exactly.

Domains are discovered from evals/*/golden_questions.yml (sales, customer, product, analytics, ...); pytest ids are
`domain::id`. SQL text (check_sql and every SQL inside `expect`) may use placeholders `{active_window_days}` etc.; they
are filled from the `vars:` block of warehouse/dbt/dbt_project.yml so rule values are never hard-coded in the YAML.
Tool outputs are navigated with the path syntax documented in evals/README.md (`a.b[0].c`, `x[key=value,k2.sub=v]`,
`x[-1]`, `x[*]`).

Phase 5 additions (documented in evals/README.md): SQL fragments (`<<name>>`, defined in evals/*/fragments.yml and
expanded when the questions are loaded), placeholders for the recommender parameters from reco/config.yml
(`{reco_cutoff}`, `{popularity_window_days}`, ...), `pick:` (a customer chosen by SQL at test time, referred to as
`{pick_<name>}`; failure messages show only the first 8 characters), `expect.only_hash_ids`, and the `customers` tools
(`recommend_for_customer`, `get_customer_profile`).
"""
from __future__ import annotations

import dataclasses
import inspect
import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
import yaml
from fdp_mcp import analysis as A
from fdp_mcp import customers as C
from fdp_mcp import search as SR
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings
from fdp_mcp.paths import get_path

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

ROOT = SETTINGS.repo_root
DBT_VARS = yaml.safe_load((ROOT / "warehouse" / "dbt" / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]
SCALAR_VARS = {k: v for k, v in DBT_VARS.items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)}


def _reco_vars() -> dict:
    """Placeholders for the recommender parameters: `<section>_<key>` of reco/config.yml (`popularity_window_days`,
    `blend_weights_repurchase`, ...) plus `reco_cutoff`, `reco_val_start`, `reco_val_end`, `reco_k`. Parameters, not code:
    the golden SQL re-derives the evaluation from these values on silver."""
    path = ROOT / "reco" / "config.yml"
    if not path.is_file():
        return {}
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    tl = cfg["timeline"]
    out = {"reco_cutoff": str(tl["eval_cutoff_date"]), "reco_val_start": str(tl["validation_start"]),
           "reco_val_end": str(tl["validation_end"]), "reco_k": cfg["k"]}
    for sec, body in cfg.items():
        if isinstance(body, dict) and sec not in ("timeline", "serving"):
            for k, v in body.items():
                if isinstance(v, dict):
                    out.update({f"{sec}_{k}_{k2}": v2 for k2, v2 in v.items()})
                elif not isinstance(v, bool):
                    out[f"{sec}_{k}"] = v
    return out


SCALAR_VARS = {**_reco_vars(), **SCALAR_VARS}   # dbt vars win on a name clash
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
SUM_FLOOR = 5e-5      # tool rounds sums to 4 decimals (sql_builders._num)
RATIO_FLOOR = 5e-9    # tool rounds ratios to 8 decimals


def render(sql: str) -> str:
    """Fill `{var}` placeholders with the dbt var values (dates stay text so `date '{as_of_date}'` works)."""
    return _PLACEHOLDER.sub(lambda m: str(SCALAR_VARS[m.group(1)]) if m.group(1) in SCALAR_VARS else m.group(0), sql)


_FRAGMENT = re.compile(r"<<(\w+)>>")


def load_fragments(root: Path = ROOT) -> dict[str, str]:
    """SQL fragments from evals/*/fragments.yml (`fragments: {name: text}`), expanded in questions as `<<name>>`."""
    out: dict[str, str] = {}
    for f in sorted((root / "evals").glob("*/fragments.yml")):
        for name, text in yaml.safe_load(f.read_text(encoding="utf-8"))["fragments"].items():
            assert name not in out, f"duplicate fragment {name}"
            out[name] = text
    return out


def expand(value, fragments: dict[str, str]):
    """Replace `<<name>>` in every string of a question (nested fragments allowed, unknown names fail)."""
    if isinstance(value, str):
        for _ in range(6):
            new = _FRAGMENT.sub(lambda m: fragments[m.group(1)], value)
            if new == value:
                return value
            value = new
        raise AssertionError("fragments nested too deeply")
    if isinstance(value, list):
        return [expand(v, fragments) for v in value]
    if isinstance(value, dict):
        return {k: expand(v, fragments) for k, v in value.items()}
    return value


def load_questions(root: Path = ROOT) -> list[tuple[str, dict]]:
    out = []
    fragments = load_fragments(root)
    for f in sorted((root / "evals").glob("*/golden_questions.yml")):
        for q in yaml.safe_load(f.read_text(encoding="utf-8"))["questions"]:
            if SETTINGS.target in q.get("targets", ["sample", "full"]):
                out.append((f.parent.name, expand(q, fragments)))
    return out


QUESTIONS = load_questions()
SEARCH_TOOLS = ("search_knowledge", "search_articles", "similar_articles")


@pytest.fixture(scope="module")
def ctx():
    c = T.build_context(SETTINGS)
    yield c
    c.db.close()


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(SETTINGS.duckdb_path), read_only=True)
    yield c
    c.close()


# ------------------------------------------------------------------------------------------ helpers
def draft_ctx(setup: dict, tmp_path: Path):
    """Context over a TEMP copy of semantic/ where `setup.draft` metrics ("domain.metric") are forced to draft and
    certification is required: refusal cases for the certification gate. The real files are never touched."""
    sem = tmp_path / "semantic"
    shutil.copytree(ROOT / "semantic", sem)
    for ref in setup["draft"]:
        domain, metric = ref.split(".")
        f = sem / domain / "metrics.yml"
        pattern = rf"(?ms)(^  {re.escape(metric)}:\n.*?^    status: )\w+"
        new, n = re.subn(pattern, r"\g<1>draft", f.read_text(encoding="utf-8"), count=1)
        assert n == 1, f"metric block {ref} not found"
        f.write_text(new, encoding="utf-8")
    return T.build_context(dataclasses.replace(SETTINGS, semantic_override=sem, require_certified=True))


def call_tool(q: dict, ctx, **overrides):
    fn = getattr(T, q["tool"], None) or getattr(A, q["tool"], None) or getattr(C, q["tool"], None) or getattr(SR, q["tool"])
    kwargs = dict(q.get("args") or {}) | overrides
    params = inspect.signature(fn).parameters
    if "require_certified" in params and "require_certified" not in kwargs:   # args may force True (refusal cases)
        kwargs["require_certified"] = False
    if "ctx" not in params:                         # search tools read the RAG indexes, not the warehouse context
        return fn(**kwargs)
    return fn(**kwargs, ctx=ctx)


def _flat(value) -> list:
    return [x for v in value for x in _flat(v)] if isinstance(value, list) else [value]


_OPS = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b,
        "gt": lambda a, b: a > b, "ge": lambda a, b: a >= b}


def _contains(value, text: str) -> bool:
    if isinstance(value, str):
        return text in value
    return any(text in str(v) for v in value)


def _close(got, exp, rel=1e-9, abs_=SUM_FLOOR) -> bool:
    if isinstance(exp, (int, float)) and isinstance(got, (int, float)) and not isinstance(exp, bool):
        return got == pytest.approx(exp, rel=rel, abs=abs_)
    return got == exp


def _same(got, exp) -> bool:
    return _close(got, exp)


def _sql_value(spec, con):
    """A `sql_equals` entry is a SQL string, or {sql, rel, abs} to allow the tool's output rounding."""
    spec = {"sql": spec} if isinstance(spec, str) else spec
    value = con.execute(render(spec["sql"])).fetchone()[0]
    value = float(value) if isinstance(value, Decimal) else value
    return value, spec.get("rel", 1e-9), spec.get("abs", SUM_FLOOR)


def _check_table(spec: dict, result: dict, con) -> None:
    """`table`: rows of the tool output (`path`) keyed by `key` {sql column: item path} must equal the rows of `sql`;
    `columns` {sql column: item path or {path, abs, rel}} are compared with tolerance. `subset: true` lets the tool
    return only some of the sql rows (top-N lists)."""
    cur = con.execute(render(spec["sql"]))
    cols = [d[0] for d in cur.description]
    exp = {tuple(str(r[cols.index(k)]) for k in spec["key"]): dict(zip(cols, r, strict=True)) for r in cur.fetchall()}
    assert exp, "table sql returned no rows"
    got = {}
    for item in get_path(result, spec["path"]):
        key = tuple(str(get_path(item, p)) for p in spec["key"].values())
        assert key not in got, f"duplicate row {key}"
        got[key] = item
    if spec.get("subset"):
        assert got and set(got) <= set(exp), f"tool rows {sorted(set(got) - set(exp))[:5]} not in sql rows"
    else:
        assert set(got) == set(exp), f"row keys differ: tool-only {sorted(set(got) - set(exp))[:5]}, sql-only {sorted(set(exp) - set(got))[:5]}"
    bad = []
    for key, item in got.items():
        for col, c in spec["columns"].items():
            c = {"path": c} if isinstance(c, str) else c
            val = get_path(item, c["path"])
            if not _close(val, exp[key][col], c.get("rel", 1e-9), c.get("abs", 1e-7)):
                bad.append((key, col, val, exp[key][col]))
    assert not bad, f"{len(bad)} cell(s) differ (key, column, tool, sql): {bad[:5]}"


# ------------------------------------------------------------------------------------------ retrieval expectations
def _field(item, field: str):
    return get_path(item, field) if isinstance(item, dict) else item


def _ids_at(result: dict, spec: dict, limit: int | None = None) -> list[str]:
    """Values of `field` (default `id`) over the items of the list at `path` (default `results`), first `limit` only."""
    items = get_path(result, spec.get("path", "results"))
    items = items[:limit] if limit else items
    return [str(_field(i, spec.get("field", "id"))) for i in items]


def _hit(value: str, wanted: str, prefix: bool) -> bool:
    return value.startswith(wanted) if prefix else value == wanted


def _sql_set(sql: str, con) -> set[str]:
    return {str(r[0]) for r in con.execute(render(sql)).fetchall()}


def run_retrieval_expect(expect: dict, result: dict, con) -> None:
    """Retrieval properties (labelled PROPERTY in the question notes: they bound quality, they are not exact values).

    top_k_contains    [{path?, field?, k, any_of|all_of: [ids], prefix?}]   some/all wanted ids within the first k results
    rank_of_at_most   [{path?, field?, value, max, prefix?}]                1-based rank of the first match is <= max
    all_equal         [{path, value}]                                        every item at path (a [*] path) equals value
    all_match         [{path, regex}]                                        every item at path matches the regex
    all_rows_match_filter [{path?, key, sql, min_rows?}]                    every result's key is in the silver SQL set
    min_precision     [{path?, key, sql, k?, min_count?, min?, vs_chance?}] share of the first k results inside the silver
                       SQL set: at least min(min_count, size of the set) rows, and/or a fraction `min`, and/or
                       chance + margin where chance = size of the set / count of `universe_sql` (default silver.articles)
    """
    for spec in expect.get("top_k_contains") or []:
        ids, pre = _ids_at(result, spec, spec["k"]), spec.get("prefix", False)
        if "any_of" in spec:
            assert any(_hit(i, w, pre) for i in ids for w in spec["any_of"]), \
                f"none of {spec['any_of']} in the top {spec['k']}: {ids}"
        for w in spec.get("all_of") or []:
            assert any(_hit(i, w, pre) for i in ids), f"{w!r} not in the top {spec['k']}: {ids}"
    for spec in expect.get("rank_of_at_most") or []:
        ids = _ids_at(result, spec)
        rank = next((n for n, i in enumerate(ids, 1) if _hit(i, spec["value"], spec.get("prefix", False))), None)
        assert rank is not None and rank <= spec["max"], f"{spec['value']!r} has rank {rank}, want <= {spec['max']}: {ids[:10]}"
    for spec in expect.get("all_equal") or []:
        got = get_path(result, spec["path"])
        assert got and all(v == spec["value"] for v in got), f"{spec['path']}: not all equal to {spec['value']!r}: {sorted(set(map(str, got)))}"
    for spec in expect.get("all_match") or []:
        got = get_path(result, spec["path"])
        assert got and all(re.fullmatch(spec["regex"], str(v), re.DOTALL) for v in got), \
            f"{spec['path']}: not every value matches {spec['regex']!r}: {[v for v in got if not re.fullmatch(spec['regex'], str(v), re.DOTALL)][:3]}"
    for spec in expect.get("all_rows_match_filter") or []:
        keys, allowed = _ids_at(result, {**spec, "field": spec["key"]}), _sql_set(spec["sql"], con)
        assert len(keys) >= spec.get("min_rows", 1), f"only {len(keys)} result row(s), want >= {spec.get('min_rows', 1)}"
        stray = [k for k in keys if k not in allowed]
        assert not stray, f"{len(stray)} of {len(keys)} result row(s) violate the filter (checked on silver): {stray[:5]}"
    for spec in expect.get("min_precision") or []:
        top = _ids_at(result, {**spec, "field": spec["key"]}, spec.get("k"))
        relevant = _sql_set(spec["sql"], con)
        assert top, "no results to score"
        hits = sum(k in relevant for k in top)
        if "min_count" in spec:
            need = min(spec["min_count"], len(relevant))
            assert hits >= need, f"{hits} of the top {len(top)} are relevant, want >= {need} (relevant in silver: {len(relevant)})"
        if "min" in spec:
            assert hits / len(top) >= spec["min"], f"precision {hits / len(top):.2f} < {spec['min']} ({hits}/{len(top)})"
        if "vs_chance" in spec:
            universe = con.execute(render(spec["vs_chance"].get("universe_sql", "select count(*) from silver.articles"))).fetchone()[0]
            chance = len(relevant) / universe
            need = chance + spec["vs_chance"]["margin"]
            assert hits / len(top) >= need, \
                f"precision {hits / len(top):.2f} ({hits}/{len(top)}) is not {spec['vs_chance']['margin']} above chance {chance:.3f}"


def run_expect(expect: dict, result: dict, con) -> None:
    run_retrieval_expect(expect, result, con)
    for key in expect.get("keys", []):
        assert key in result, f"missing key {key!r}; have {sorted(result)}"
    for path, want in (expect.get("equals") or {}).items():
        assert get_path(result, path) == want, f"{path}: got {get_path(result, path)!r}, want {want!r}"
    for path, n in (expect.get("length") or {}).items():
        assert len(get_path(result, path)) == n, f"{path}: length {len(get_path(result, path))}, want {n}"
    for path, text in (expect.get("contains") or {}).items():
        assert _contains(get_path(result, path), text), f"{path} does not contain {text!r}"
    for path, text in (expect.get("not_contains") or {}).items():
        assert not _contains(get_path(result, path), text), f"{path} must not contain {text!r}"
    for spec in expect.get("any") or []:
        items = get_path(result, spec["path"])
        assert any(all(i.get(k) == v for k, v in spec["match"].items()) for i in items), \
            f"no item in {spec['path']} matches {spec['match']}"
    for path, spec in (expect.get("sql_equals") or {}).items():
        want, rel, abs_ = _sql_value(spec, con)
        got = get_path(result, path)
        assert _close(got, want, rel, abs_), f"{path}: got {got!r}, sql says {want!r}"
    for spec in expect.get("sum_vs") or []:
        # sum of the numbers at `sum` paths (a path with [*] contributes every item) against a SQL scalar or other paths
        lhs = sum(x for p in spec["sum"] for x in _flat(get_path(result, p)))
        if "sql" in spec:
            rhs = con.execute(render(spec["sql"])).fetchone()[0]
        else:
            rhs = sum(x for p in spec["vs"] for x in _flat(get_path(result, p)))
        op, tol = spec.get("op", "eq"), spec.get("abs", 1e-6)
        ok = _close(lhs, rhs, 1e-9, tol) if op == "eq" else (not _close(lhs, rhs, 1e-9, tol) if op == "ne" else _OPS[op](lhs, rhs))
        assert ok, f"sum {spec['sum']} = {lhs!r} is not {op} {rhs!r}"
    for spec in expect.get("table") or []:
        _check_table(spec, result, con)
    for i, sql in enumerate(expect.get("sql_true") or []):    # invariants: each SQL returns one value that must be true
        assert con.execute(render(sql)).fetchone()[0] is True, f"sql_true[{i}] is not true"
    for spec in expect.get("in_range") or []:                 # every non-null number at `path` lies in [min, max]
        bad = [v for v in _flat(get_path(result, spec["path"])) if v is not None
               and not spec.get("min", float("-inf")) - 1e-12 <= v <= spec.get("max", float("inf")) + 1e-12]
        assert not bad, f"{spec['path']}: {len(bad)} value(s) outside [{spec.get('min')}, {spec.get('max')}]: {bad[:3]}"
    if "only_hash_ids" in expect:        # privacy: no other customer id (64-character hash) anywhere in the answer
        allowed = set(expect["only_hash_ids"])
        stray = set(re.findall(r"\b[0-9a-f]{64}\b", json.dumps(result, default=str))) - allowed
        assert not stray, f"{len(stray)} customer id(s) other than the requested one appear in the answer"


def _key_cols(q: dict, columns: list[str]) -> list[str]:
    metric_ids = set(q["args"].get("metrics") or [])
    return [c for c in columns if c not in metric_ids]


def tool_rows(q: dict, result: dict, key_cols: list[str]) -> dict[tuple, dict]:
    rows = {}
    for r in result["data"]:
        flat = {"period": r.get("period"), "value": r.get("value"), **(r.get("keys") or {}),
                **{k: v for k, v in r.items() if k != "metrics"}}
        key = tuple(str(flat[c]) for c in key_cols)
        assert key not in rows, f"duplicate tool row {key}"
        rows[key] = r["metrics"]
    return rows


def compare_numbers(q: dict, result: dict, con) -> dict[tuple, dict]:
    cur = con.execute(render(q["check_sql"]))
    columns = [d[0] for d in cur.description]
    key_cols = _key_cols(q, columns)
    expected = {tuple(str(v) for v in row[: len(key_cols)]): dict(zip(columns, row, strict=True)) for row in cur.fetchall()}
    assert expected, "check_sql returned no rows"
    got = tool_rows(q, result, key_cols)
    assert set(got) == set(expected), f"row keys differ: tool-only {sorted(set(got) - set(expected))[:5]}, sql-only {sorted(set(expected) - set(got))[:5]}"
    tol = float(q.get("tolerance", 1e-9))
    additivity = {m["id"]: m["additivity"] for m in result["metrics"]}
    bad = []
    for key, exp_row in expected.items():
        for metric in q["args"]["metrics"]:
            exp, val = exp_row[metric], got[key][metric]
            if exp is None or val is None:
                if exp != val:
                    bad.append((key, metric, val, exp))
            elif isinstance(exp, int):
                if int(val) != exp:                                  # counts: exact
                    bad.append((key, metric, val, exp))
            else:
                floor = RATIO_FLOOR if additivity[metric] == "ratio" else SUM_FLOOR
                if abs(float(val) - float(exp)) > tol * abs(float(exp)) + floor:
                    bad.append((key, metric, val, exp))
    assert not bad, f"{len(bad)} cell(s) differ (key, metric, tool, sql): {bad[:5]}"
    return got


# ------------------------------------------------------------------------------------------ tests
def _all_sql(q: dict) -> list[str]:
    expect = q.get("expect") or {}
    out = [q.get("check_sql") or "", (q.get("non_additive") or {}).get("total_sql") or ""]
    out += [v if isinstance(v, str) else v["sql"] for v in (expect.get("sql_equals") or {}).values()]
    out += [s["sql"] for s in expect.get("sum_vs") or [] if "sql" in s]
    out += [s["sql"] for s in expect.get("table") or []]
    out += list(expect.get("sql_true") or [])
    out += list((q.get("pick") or {}).values())
    for key in ("all_rows_match_filter", "min_precision"):
        out += [s["sql"] for s in expect.get(key) or []]
    return [s for s in out if s]


# rule values that must come from dbt vars (placeholders), never as literals, in the customer and product questions
_HARD_CODED = re.compile(r"(?<![\w.\-])(90|180|0\.01|0\.4|0\.6)(?![\w\-])")


def test_questions_loaded_and_independent_of_marts():
    assert QUESTIONS, "no golden questions found under evals/*/golden_questions.yml"
    ids = [(d, q["id"]) for d, q in QUESTIONS]
    assert len(ids) == len(set(ids)), "duplicate golden question ids"
    for _, q in QUESTIONS:
        for sql in _all_sql(q):
            assert "gold." not in sql and "mart_" not in sql and "fact_" not in sql, f"{q['id']}: SQL must read silver only"


def test_sql_placeholders_resolve_and_rule_values_are_not_hard_coded():
    for domain, q in QUESTIONS:
        for sql in _all_sql(q):
            left = [p for p in _PLACEHOLDER.findall(render(sql)) if not p.startswith("pick_")]
            assert not left, f"{q['id']}: unknown placeholder(s) {left}; known: {sorted(SCALAR_VARS)}"
            if domain in ("customer", "product"):
                hit = _HARD_CODED.findall(sql)
                assert not hit, f"{q['id']}: hard-coded rule value(s) {hit}; use a dbt var placeholder"


def test_covers_reference_problem_statement_ids():
    for _, q in QUESTIONS:
        for c in q.get("covers") or []:
            assert re.fullmatch(r"Q\d{2}", c), f"{q['id']}: bad covers id {c!r}"


_ID_RE = re.compile(r"^[A-Za-z0-9]{1,64}$")


def bind_picks(q: dict, con) -> tuple[dict, list[str]]:
    """`pick: {name: sql}`: run each SQL (silver only, first column of the first row = a customer id) and replace
    `{pick_<name>}` in the whole question. The ids are returned so failure messages can be redacted."""
    picks = q.get("pick")
    if not picks:
        return q, []
    ids: dict[str, str] = {}
    for name, sql in picks.items():
        row = con.execute(render(sql)).fetchone()
        assert row, f"pick {name!r}: no customer satisfies the pick SQL"
        assert _ID_RE.match(row[0]), f"pick {name!r}: not a customer id"
        ids[f"{{pick_{name}}}"] = row[0]

    def sub(v):
        if isinstance(v, str):
            for ph, cid in ids.items():
                v = v.replace(ph, cid)
            return v
        if isinstance(v, list):
            return [sub(i) for i in v]
        if isinstance(v, dict):
            return {k: sub(i) for k, i in v.items()}
        return v

    return {k: sub(v) for k, v in q.items() if k != "pick"}, list(ids.values())


def redact(text: str, ids: list[str]) -> str:
    for cid in ids:
        text = text.replace(cid, cid[:8] + "...")
    return text


@pytest.mark.parametrize("domain,q", QUESTIONS, ids=[f"{d}::{q['id']}" for d, q in QUESTIONS])
def test_golden_question(domain, q, ctx, con, tmp_path):
    q, ids = bind_picks(q, con)
    if ids:
        try:
            return _golden(domain, q, ctx, con, tmp_path)
        except Exception as exc:  # noqa: BLE001 - never print a full customer id
            raise AssertionError(f"{type(exc).__name__}: {redact(str(exc), ids)}") from None
    return _golden(domain, q, ctx, con, tmp_path)


def _golden(domain, q, ctx, con, tmp_path):
    expect = q.get("expect") or {}
    if q.get("setup"):
        ctx = draft_ctx(q["setup"], tmp_path)
        try:
            return _run_question(domain, q, ctx, con, expect)
        finally:
            ctx.db.close()
    return _run_question(domain, q, ctx, con, expect)


def _run_question(domain, q, ctx, con, expect):
    if q["tool"] in SEARCH_TOOLS and SR.rr.load_index("products" if q["tool"] != "search_knowledge" else "business") is None:
        pytest.skip("RAG index not built (uv run python -m rag.build_index)")
    if "raises" in expect:
        with pytest.raises(T.FdpError, match=re.escape(expect["raises"])):
            call_tool(q, ctx)
        return
    result = call_tool(q, ctx)
    if q.get("check_sql"):
        got = compare_numbers(q, result, con)
        na = q.get("non_additive")
        if na:
            total = call_tool(q, ctx, breakdown=None)
            cur = con.execute(render(na["total_sql"]))
            cols = [d[0] for d in cur.description]
            exp_total = dict(zip(cols, cur.fetchone(), strict=True))
            for metric in q["args"]["metrics"]:
                t = total["data"][0]["metrics"][metric]
                assert t == exp_total[metric]
                assert t < sum(v[metric] for v in got.values()), f"{metric}: total must be below the sum of rows"
    run_expect(expect, result, con)
