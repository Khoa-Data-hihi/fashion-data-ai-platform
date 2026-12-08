"""pytest plugin used ONLY by test_search_mutation_proofs.py: search_knowledge ignores `kind` (the mask is dropped)."""
import fdp_mcp.search as S

_orig = S.rr.search


def _search(index, query, k, mask=None, query_vec=None, **kw):
    if "kind" in index.columns:
        mask = None
    return _orig(index, query, k, mask=mask, query_vec=query_vec, **kw)


S.rr.search = _search
