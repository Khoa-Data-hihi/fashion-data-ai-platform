"""pytest plugin used ONLY by test_search_mutation_proofs.py: similar_articles returns the input article as its own
first neighbour (in memory, no file changes)."""
import dataclasses

import fdp_mcp.search as S

_orig = S.rr.nearest


def _nearest(index, row, k):
    hits = _orig(index, row, k)
    me = dataclasses.replace(hits[0], id=index.ids[row], index=row, score=1.0)
    return ([me] + hits)[:k]


S.rr.nearest = _nearest
