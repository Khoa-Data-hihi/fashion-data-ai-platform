"""pytest plugin used ONLY by test_mutation_proofs.py (`-p mutation_rca_scale`): scales the additive RCA contribution
shares by 1.01 in memory. It changes no file; the RCA goldens must then fail. Never loaded in a normal run."""
import fdp_mcp.rca as R

_original = R.additive_attribution
SCALE = 1.01


def _scaled(*args, **kwargs):
    out = _original(*args, **kwargs)
    for item in out["items"]:
        if item.get("contribution") is not None:
            item["contribution"] *= SCALE
    for key in ("sum_contributions", "explains_top1_pct", "explains_top3_pct"):
        if out.get(key) is not None:
            out[key] *= SCALE
    return out


R.additive_attribution = _scaled
