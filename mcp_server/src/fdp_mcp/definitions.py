"""Data definitions read from dbt's manifest.json (column descriptions + meta). Read-only, optional."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class DefinitionError(ValueError):
    pass


@dataclass
class Manifest:
    nodes: dict[tuple[str, str], dict[str, Any]]      # (schema, name) -> manifest node

    @classmethod
    def load(cls, path: Path) -> Manifest:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        nodes: dict[tuple[str, str], dict[str, Any]] = {}
        for n in raw.get("nodes", {}).values():
            if n.get("resource_type") in ("model", "seed"):
                nodes[(n["schema"], n["name"])] = n
        return cls(nodes)

    @classmethod
    def from_nodes(cls, nodes: list[dict[str, Any]]) -> Manifest:
        return cls({(n["schema"], n["name"]): n for n in nodes})

    # -- lookups ---------------------------------------------------------------------------------------
    def table_names(self) -> list[str]:
        return sorted(f"{s}.{n}" for s, n in self.nodes)

    def resolve_table(self, table: str) -> tuple[str, str]:
        t = (table or "").strip().lower()
        if "." in t:
            schema, name = t.split(".", 1)
            if (schema, name) in self.nodes:
                return schema, name
        else:
            hits = [k for k in self.nodes if k[1] == t]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                raise DefinitionError(f"Table name {table!r} is ambiguous: use one of "
                                      f"{sorted(f'{s}.{n}' for s, n in hits)}.")
        raise DefinitionError(f"Unknown table {table!r}. Available: {self.table_names()}")

    def table(self, table: str) -> dict[str, Any]:
        return self.nodes[self.resolve_table(table)]

    def column(self, table: str, column: str) -> dict[str, Any]:
        node = self.table(table)
        cols = node.get("columns") or {}
        if column not in cols:
            raise DefinitionError(f"Unknown column {column!r} in {'.'.join(self.resolve_table(table))}. "
                                  f"Available: {sorted(cols)}")
        return cols[column]

    def has_definition(self, qualified: str) -> bool:
        """`schema.table.column` has a non-empty description in the manifest."""
        parts = qualified.split(".")
        if len(parts) != 3 or (parts[0], parts[1]) not in self.nodes:
            return False
        col = (self.nodes[(parts[0], parts[1])].get("columns") or {}).get(parts[2])
        return bool(col and (col.get("description") or "").strip())


def column_summary(name: str, col: dict[str, Any]) -> dict[str, Any]:
    meta = col.get("meta") or {}
    return {"column": name, "type": col.get("data_type"), "definition": (col.get("description") or "").strip(),
            "business_name": meta.get("business_name"), "unit": meta.get("unit"), "caveat": meta.get("caveat"),
            "allowed_values": meta.get("allowed_values")}
