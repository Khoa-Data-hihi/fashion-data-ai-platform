"""pytest plugin used ONLY by test_search_mutation_proofs.py: similar_articles returns the neighbours of an unrelated
article (row + 777), so the similarity carries no information about the input (in memory, no file changes)."""
import fdp_mcp.search as S

_orig = S.rr.nearest


def _nearest(index, row, k):
    return _orig(index, (row + 777) % len(index.ids), k)


S.rr.nearest = _nearest
