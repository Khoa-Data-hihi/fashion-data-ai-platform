"""Validate semantic/business_rules.yml and semantic/glossary.yml. Exit 1 on problems."""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1] / "semantic"
RULE_KEYS = {"id", "name", "rule", "value", "why", "used_by", "enforced_by", "status"}
TERM_KEYS = {"id", "term", "definition", "synonyms", "metrics_using", "rule_refs"}
STATUSES = {"proposed", "approved"}
TESTS = {p.stem for p in (ROOT.parent / "warehouse" / "dbt" / "tests").rglob("*.sql")}


def load(name):
    with open(ROOT / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def dupes(ids):
    return {i for i in ids if ids.count(i) > 1}


def main():
    errs = []
    rules = load("business_rules.yml").get("rules", [])
    terms = load("glossary.yml").get("terms", [])

    for d in dupes([r.get("id") for r in rules]):
        errs.append(f"duplicate rule id {d}")
    for d in dupes([t.get("id") for t in terms]):
        errs.append(f"duplicate glossary id {d}")

    for r in rules:
        rid = r.get("id", "?")
        for k in sorted(RULE_KEYS - r.keys()):
            errs.append(f"{rid}: missing key {k}")
        if r.get("status") not in STATUSES:
            errs.append(f"{rid}: status must be one of {sorted(STATUSES)}")
        if not isinstance(r.get("value"), dict):
            errs.append(f"{rid}: value must be a mapping")
        eb = r.get("enforced_by")
        if not isinstance(eb, dict) or not {"dbt_var", "test"} <= eb.keys():
            errs.append(f"{rid}: enforced_by needs dbt_var and test")
        elif not re.fullmatch(rf"assert_{rid.lower()}_\w+", str(eb["test"])) and str(eb["test"]) not in TESTS:
            errs.append(f"{rid}: test name must match assert_{rid.lower()}_<slug> or be an existing singular test in warehouse/dbt/tests")
        if re.search(r"[€$]", yaml.safe_dump(r.get("value"))):
            errs.append(f"{rid}: value mentions a currency symbol")
        if rid == "BR05" and r.get("confirmed") is not False:
            errs.append("BR05: confirmed must be false")

    rule_ids = {r.get("id") for r in rules}
    for t in terms:
        tid = t.get("id", "?")
        for k in sorted(TERM_KEYS - t.keys()):
            errs.append(f"glossary {tid}: missing key {k}")
        for ref in t.get("rule_refs") or []:
            if ref not in rule_ids:
                errs.append(f"glossary {tid}: unknown rule_ref {ref}")

    if errs:
        print("\n".join(errs))
        return 1
    print(f"OK: {len(rules)} rules, {len(terms)} glossary terms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
