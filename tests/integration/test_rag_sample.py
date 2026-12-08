"""RAG search on the built sample warehouse (read-only). The index is built into a tmp dir (FDP_RAG_DIR), never into
the shared var/rag. Relevance checks use the catalogue's own attributes, not wording luck of the synthetic text; they hold
for the embedding backend and for the BM25-only fallback alike. Only aggregates and shortened ids are printed."""
import asyncio
import json
import os
import sys
from collections import Counter

import duckdb
import pytest
from fdp_mcp import search as S
from fdp_mcp.env import load_settings

from rag import build_index as B
from rag import retriever as R

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("rag_index")
    mp = pytest.MonkeyPatch()
    mp.setenv("FDP_RAG_DIR", str(out))
    meta = B.build(root=SETTINGS.repo_root, db_path=SETTINGS.duckdb_path, directory=out, log=lambda *_: None)
    yield out, meta
    mp.undo()


@pytest.fixture(scope="module")
def catalogue():
    con = duckdb.connect(str(SETTINGS.duckdb_path), read_only=True)
    rows = con.execute("SELECT article_id, product_type_name, colour_group_name, product_group_name "
                       "FROM silver.articles ORDER BY article_id").fetchall()
    con.close()
    return rows


def test_build_counts_and_metadata(built, catalogue):
    out, meta = built
    assert meta["corpora"]["products"]["count"] == len(catalogue) > 0
    biz = meta["corpora"]["business"]
    assert biz["count"] > 100 and {"metric", "term", "rule", "tree", "column"} <= set(biz["by_kind"])
    assert meta["embedding_backend"] in ("fastembed", "none")
    print(f"\nbackend={meta['embedding_backend']} business={biz['by_kind']} articles={len(catalogue)} "
          f"seconds={biz['seconds']}+{meta['corpora']['products']['seconds']}")
    idx = R.load_index("products", out)
    assert idx.ids[0] == catalogue[0][0] and len(idx.ids[0]) == 10                            # text id, leading zero kept
    st = S.search_knowledge("sales", 1)["index_status"]
    assert st["status"] == "ok", st                                                           # not stale against the repo


def test_knowledge_relevance(built):
    top3 = [x["id"] for x in S.search_knowledge("what does active customer mean", 3)["results"]]
    print("\nactive customer top3:", top3)
    assert "term:active_customer" in top3 or "metric:customer:active_customers" in top3
    r = S.search_knowledge("net sales", 5)
    print("net sales top5:", [x["id"] for x in r["results"]])
    assert "rule:BR01" in [x["id"] for x in r["results"]]
    assert S.search_knowledge("net sales", 3, kind="rule")["results"][0]["id"] == "rule:BR01"
    assert all(x["kind"] == "rule" for x in S.search_knowledge("active", 5, kind="rule")["results"])
    assert all(len(x["snippet"]) <= 400 and x["source"] for x in r["results"])


def test_product_query_by_type_and_colour_finds_matching_items(built, catalogue):
    groups: dict[tuple[str, str], list[str]] = {}
    for aid, ptype, colour, _g in catalogue:
        groups.setdefault((ptype, colour), []).append(aid)
    candidates = [(k, v) for k, v in sorted(groups.items()) if len(v) >= 3][:: max(1, len(groups) // 40)][:10]
    assert candidates
    passed = 0
    for (ptype, colour), ids in candidates:
        r = S.search_articles(f"{ptype} {colour}", None, 10)
        got = [x for x in r["results"] if x["product_type"] == ptype and x["colour_group"] == colour]
        passed += len(got) >= min(3, len(ids)) or ids[0] in [x["article_id"] for x in r["results"]]
    print(f"\nquery 'type colour': {passed}/{len(candidates)} queries had >= min(3, n) same type+colour items in top 10")
    assert passed >= 0.8 * len(candidates)
    # exact filter really filters
    ptype, colour = candidates[0][0]
    f = S.search_articles("anything", {"product_type": ptype.lower(), "colour_group": colour}, 10)
    assert f["results"] and all(x["product_type"] == ptype and x["colour_group"] == colour for x in f["results"])
    with pytest.raises(S.FdpError, match="Unknown colour_group"):
        S.search_articles("dress", {"colour_group": "Not A Colour"})


def test_similar_articles_beats_chance(built, catalogue):
    n = len(catalogue)
    share = Counter(g for *_, g in catalogue)
    chance = sum((c / n) ** 2 for c in share.values())              # P(two random articles share a product group)
    sample = [catalogue[i] for i in range(0, n, max(1, n // 100))]
    same = total = 0
    for aid, _t, _c, group in sample:
        r = S.similar_articles(aid, 10)
        assert aid not in [x["article_id"] for x in r["results"]] and len(r["results"]) == 10
        same += sum(x["product_group"] == group for x in r["results"])
        total += len(r["results"])
    rate = same / total
    print(f"\nsimilar_articles same product group: {rate:.3f} vs chance {chance:.3f} ({len(sample)} articles)")
    assert rate > chance + 0.15
    with pytest.raises(S.FdpError, match="not in the product catalogue"):
        S.similar_articles("0000000000")


def test_protocol_stdio_search_tools(built):
    from mcp import Client, StdioServerParameters

    out, _ = built
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "fdp_mcp.server"], cwd=str(SETTINGS.repo_root),
        env={**os.environ, "FDP_DUCKDB_PATH": str(SETTINGS.duckdb_path), "FDP_RAG_DIR": str(out)})

    async def run():
        async with Client(params) as client:
            tools = await client.list_tools()
            k = await client.call_tool("search_knowledge", {"query": "net sales", "k": 3})
            a = await client.call_tool("search_articles", {"query": "black trousers", "filters": {"colour_group": "Black"}, "k": 3})
            bad = await client.call_tool("similar_articles", {"article_id": "not-an-id"})
            return tools.tools, k, a, bad

    tools, k, a, bad = asyncio.run(asyncio.wait_for(run(), 180))
    names = {t.name for t in tools}
    assert len(names) == 20 and {"search_knowledge", "search_articles", "similar_articles"} <= names
    kp, ap = json.loads(k.content[0].text), json.loads(a.content[0].text)
    assert kp["index_status"]["status"] == "ok" and kp["results"]
    assert ap["results"] and all(x["colour_group"] == "Black" for x in ap["results"])
    assert bad.is_error and "digits" in bad.content[0].text
