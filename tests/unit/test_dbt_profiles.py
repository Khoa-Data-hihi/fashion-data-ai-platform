"""The dbt profile must set DuckDB's temp_directory once at open (config_options), never per connection (settings).

A per-connection `SET temp_directory` fails with 'Cannot switch temporary directory after the current one has
been used' as soon as one dbt thread has spilled to disk and another opens a connection.
"""

from __future__ import annotations

from pathlib import Path

import yaml

PROFILES = Path(__file__).resolve().parents[2] / "warehouse" / "dbt" / "profiles.yml"


def test_temp_directory_is_a_config_option_for_every_target():
    outputs = yaml.safe_load(PROFILES.read_text(encoding="utf-8"))["fdp"]["outputs"]
    assert {"sample", "full", "scale"} <= set(outputs)
    for name, target in outputs.items():
        assert "temp_directory" in target["config_options"], name
        assert "temp_directory" not in target.get("settings", {}), name
