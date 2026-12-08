"""Load and validate reco/config.yml."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).with_name("config.yml")
MODELS = ("popularity", "age_band_popularity", "repurchase", "bought_together", "blend")
BLEND_SOURCES = ("repurchase", "bought_together", "age_band_popularity", "popularity")


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8"))
    validate(cfg)
    return cfg


def validate(cfg: dict[str, Any]) -> None:
    if cfg.get("k") != 12:
        raise ValueError("k must be 12 (output columns are *_at_12)")
    for section in ("timeline", "popularity", "age_band_popularity", "repurchase", "bought_together",
                    "blend", "activity", "serving"):
        if section not in cfg:
            raise ValueError(f"config section missing: {section}")
    weights = cfg["blend"]["weights"]
    if set(weights) != set(BLEND_SOURCES) or any(float(w) < 0 for w in weights.values()):
        raise ValueError(f"blend.weights must cover exactly {BLEND_SOURCES} with non-negative values")
    tl = cfg["timeline"]
    for key in ("as_of_date", "eval_cutoff_date", "validation_start", "validation_end"):
        date.fromisoformat(str(tl[key]))
    if not (date.fromisoformat(str(tl["eval_cutoff_date"])) < date.fromisoformat(str(tl["validation_start"]))
            <= date.fromisoformat(str(tl["validation_end"]))):
        raise ValueError("timeline must satisfy cutoff < validation_start <= validation_end")
    for name in ("popularity", "age_band_popularity", "repurchase", "bought_together"):
        if int(cfg[name]["pool_size"]) < cfg["k"]:
            raise ValueError(f"{name}.pool_size must be >= k")


def timeline_dates(cfg: dict[str, Any]) -> dict[str, date]:
    return {k: date.fromisoformat(str(v)) for k, v in cfg["timeline"].items()}
