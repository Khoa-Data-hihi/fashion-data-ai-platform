"""Profile the three bronze H&M Parquet files with DuckDB and write a Markdown section.

Aggregates only: no raw rows, no customer or article ids are ever printed or written.
The section is injected between HTML-comment markers in docs/data-discovery.md so the rest of the
document is preserved.

    uv run python scripts/profile_data.py --source sample
    uv run python scripts/profile_data.py --source raw
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from statistics import median

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hm_schema

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "sample": (ROOT / "warehouse" / "data" / "sample", "Profile: sample (synthetic)"),
    "raw": (ROOT / "warehouse" / "data" / "raw" / "hm", "Profile: real Kaggle data"),
}
DEFAULT_OUT = ROOT / "docs" / "data-discovery.md"
CLOSURE_START = date(2020, 3, 16)
CLOSURE_END = date(2020, 6, 1)  # Monday of the last closure week
BASELINE_WEEKS = 8
DROP_THRESHOLD = 0.30
ASSUMED_CLUB = {"ACTIVE", "PRE-CREATE", "LEFT CLUB"}
NEW_CUSTOMER_START = date(2019, 3, 1)  # BR03
LAUNCH_WARMUP_WEEKS = 8  # BR08
AGE_BAND_SQL = (
    "CASE WHEN age IS NULL THEN 'Unknown' WHEN age < 25 THEN '<25' WHEN age < 35 THEN '25-34' "
    "WHEN age < 45 THEN '35-44' WHEN age < 55 THEN '45-54' ELSE '55+' END"
)
AGE_BAND_ORDER = ["<25", "25-34", "35-44", "45-54", "55+", "Unknown"]


def md_table(headers: list[str], rows: list[list]) -> str:
    def fmt(v) -> str:
        if isinstance(v, float):
            return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.1f}"
        if isinstance(v, int):
            return f"{v:,}"
        return "NULL" if v is None else str(v)

    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def short_hashes(source: str, data_dir: Path) -> list[str]:
    """Truncated (12 hex) file hashes from the manifest, so no full 64-hex digest lands in docs."""
    path = data_dir / "sample_manifest.json" if source == "sample" else ROOT / "warehouse" / "data" / "snapshot.json"
    if not path.is_file():
        return [f"no manifest found at `{path.name}`"]
    found: list[str] = []

    def walk(node, label=""):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "sha256" and isinstance(v, str):
                    found.append(f"`{label}` sha256 `{v[:12]}...`")
                else:
                    walk(v, k if isinstance(v, dict) else label)
        elif isinstance(node, list):
            for v in node:
                walk(v, label)

    walk(json.loads(path.read_text(encoding="utf-8")))
    return found or [f"`{path.name}` has no sha256 entries"]


class Profiler:
    def __init__(self, data_dir: Path):
        problems = hm_schema.validate_parquet_dir(data_dir)
        if problems:
            raise SystemExit("invalid parquet dir: " + "; ".join(problems))
        self.con = duckdb.connect()
        for t, f in hm_schema.PARQUET_FILES.items():
            p = (data_dir / f).as_posix().replace("'", "''")
            self.con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{p}')")
        self.con.execute("CREATE VIEW tx_week AS SELECT date_trunc('week', t_dat)::DATE AS wk, * FROM transactions")

    def q(self, sql: str) -> list[tuple]:
        return self.con.execute(sql).fetchall()

    def one(self, sql: str) -> tuple:
        return self.q(sql)[0]

    # --- sections -------------------------------------------------------------------------
    def counts(self) -> str:
        rows = [[t, self.one(f"SELECT count(*) FROM {t}")[0]] for t in hm_schema.TABLES]
        lo, hi = self.one("SELECT min(t_dat), max(t_dat) FROM transactions")
        n_days = self.one("SELECT count(DISTINCT t_dat) FROM transactions")[0]
        fut = self.one(f"SELECT count(*) FROM transactions WHERE t_dat > DATE '{hm_schema.AS_OF_DATE}'")[0]
        out = md_table(["table", "rows"], rows)
        out += f"\n\nDate range: **{lo}** to **{hi}** ({n_days:,} distinct days; expected {hm_schema.DATA_START} to {hm_schema.AS_OF_DATE})."
        out += f"\n\nFuture-dated rows (t_dat > {hm_schema.AS_OF_DATE}): **{fut:,}**."
        return out

    def weekly(self) -> tuple[str, dict[int, tuple[float, float]]]:
        rows = self.q("SELECT wk, sales_channel_id, count(*) FROM tx_week GROUP BY ALL ORDER BY 1, 2")
        lo, hi = self.one("SELECT min(t_dat), max(t_dat) FROM transactions")
        first_full = (lo + timedelta(days=(7 - lo.weekday()) % 7)) if lo.weekday() else lo
        last_full = hi - timedelta(days=(hi.weekday() + 1) % 7 if hi.weekday() != 6 else 0) - timedelta(days=6)
        channels = sorted({r[1] for r in rows})
        by: dict[tuple, int] = {(r[0], r[1]): r[2] for r in rows}
        weeks = sorted({r[0] for r in rows})
        full = [w for w in weeks if first_full <= w <= last_full]
        stat_rows = []
        for ch in channels:
            vals = [by.get((w, ch), 0) for w in full]
            stat_rows.append([ch, len(vals), min(vals), median(vals), max(vals)])
        tot = [sum(by.get((w, c), 0) for c in channels) for w in full]
        stat_rows.append(["all", len(tot), min(tot), median(tot), max(tot)])
        out = md_table(["channel", "full ISO weeks", "min", "median", "max"], stat_rows)
        out += "\n\nSummary excludes the first and last (partial) weeks of the period."

        base_start = CLOSURE_START - timedelta(weeks=BASELINE_WEEKS)
        base = [base_start + timedelta(weeks=i) for i in range(BASELINE_WEEKS)]
        closure = [CLOSURE_START + timedelta(weeks=i) for i in range((CLOSURE_END - CLOSURE_START).days // 7 + 1)]
        trows = [[str(w), "baseline"] + [by.get((w, c), 0) for c in channels] for w in base]
        trows += [[str(w), "closure"] + [by.get((w, c), 0) for c in channels] for w in closure]
        out += "\n\nWeekly lines around the 2020 closure (week = ISO Monday):\n\n"
        out += md_table(["week start", "window"] + [f"channel {c}" for c in channels], trows)

        means: dict[int, tuple[float, float]] = {}
        for c in channels:
            b = [by.get((w, c), 0) for w in base]
            z = [by.get((w, c), 0) for w in closure]
            means[c] = (sum(b) / len(b), sum(z) / len(z))
        return out, means

    def br05(self, means: dict[int, tuple[float, float]]) -> str:
        rows, lines, like = [], [], {}
        for c, (b, z) in sorted(means.items()):
            change = (z / b - 1) if b else float("nan")
            store_like = b > 0 and change <= -DROP_THRESHOLD
            like[c] = "Store" if store_like else "Online"
            rows.append([c, b, z, f"{change:+.1%}"])
            lines.append(
                f"- channel {c} behaves like {like[c]} "
                + ("(drops >= 30%)" if store_like else "(rises or drops < 30%)")
            )
        out = md_table(
            [
                "channel",
                f"mean weekly lines, {BASELINE_WEEKS} weeks before {CLOSURE_START}",
                f"mean weekly lines, {CLOSURE_START}..{CLOSURE_END}",
                "change",
            ],
            rows,
        )
        out += "\n\n" + "\n".join(lines)
        if like.get(1) == "Store" and like.get(2) == "Online":
            verdict = "**BR05 verdict: `1=Store, 2=Online` is SUPPORTED** (channel 1 collapses, channel 2 does not)."
        elif like.get(1) == "Online" and like.get(2) == "Store":
            verdict = "**BR05 verdict: `1=Store, 2=Online` is REFUTED** (mapping looks reversed: 1=Online, 2=Store)."
        else:
            verdict = "**BR05 verdict: INCONCLUSIVE** (both or neither channel drops by 30% or more)."
        return out + "\n\n" + verdict

    def channel_split(self) -> str:
        tot = self.one("SELECT count(*) FROM transactions")[0]
        rows = [[c, n, pct(n / tot)] for c, n in self.q("SELECT sales_channel_id, count(*) FROM transactions GROUP BY 1 ORDER BY 1")]
        return md_table(["sales_channel_id", "lines", "share"], rows)

    def duplicates(self) -> str:
        n, d = self.one(
            "SELECT sum(c), sum(c) FILTER (WHERE c > 1) FROM (SELECT count(*) c FROM transactions "
            "GROUP BY customer_id, article_id, t_dat, price, sales_channel_id)"
        )
        d = d or 0
        return (
            f"Lines sharing customer + article + day + price + channel with another line: **{d:,}** of {n:,} "
            f"(**{pct(d / n)}**). These are real repeated units and are kept (never deduplicated)."
        )

    def price(self) -> str:
        r = self.one(
            "SELECT min(price), quantile_cont(price,0.01), quantile_cont(price,0.25), median(price), "
            "quantile_cont(price,0.75), quantile_cont(price,0.99), max(price) FROM transactions"
        )
        return md_table(["min", "p01", "p25", "median", "p75", "p99", "max"], [list(r)]) + "\n\nValues are a scaled **price index**, not currency."

    def _dist(self, sql: str, label: str) -> str:
        r = self.one(
            f"SELECT min(v), quantile_cont(v,0.25), median(v), quantile_cont(v,0.75), quantile_cont(v,0.9), "
            f"quantile_cont(v,0.99), max(v), avg(v) FROM ({sql})"
        )
        return md_table([label, "min", "p25", "median", "p75", "p90", "p99", "max", "mean"], [["per customer", *r]])

    def customers(self) -> str:
        lines = self._dist("SELECT count(*) v FROM transactions GROUP BY customer_id", "lines")
        visits = self._dist(
            "SELECT count(*) v FROM (SELECT DISTINCT customer_id, t_dat, sales_channel_id FROM transactions) GROUP BY customer_id",
            "visits (customer x day x channel)",
        )
        zero, total = self.one(
            "SELECT count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM transactions t WHERE t.customer_id = c.customer_id)), "
            "count(*) FROM customers c"
        )
        return (
            f"Lines per customer (customers with at least one purchase):\n\n{lines}\n\n"
            f"Visits per customer:\n\n{visits}\n\n"
            f"Customers with 0 purchases: **{zero:,}** of {total:,} (**{pct(zero / total)}**)."
        )

    def age(self) -> str:
        total, nulls = self.one("SELECT count(*), count(*) FILTER (WHERE age IS NULL) FROM customers")
        bands = dict(self.q(f"SELECT {AGE_BAND_SQL} b, count(*) FROM customers GROUP BY 1"))
        rows = [[b, bands.get(b, 0), pct(bands.get(b, 0) / total)] for b in AGE_BAND_ORDER]
        lo, hi = self.one("SELECT min(age), max(age) FROM customers")
        return f"Age null share: **{pct(nulls / total)}** (age range {lo} to {hi}).\n\n" + md_table(["age band (BR07)", "customers", "share"], rows)

    def categorical(self) -> str:
        total = self.one("SELECT count(*) FROM customers")[0]
        out = []
        for col in ("club_member_status", "fashion_news_frequency"):
            rows = [[v, n, pct(n / total)] for v, n in self.q(f"SELECT {col}, count(*) FROM customers GROUP BY 1 ORDER BY 2 DESC")]
            out.append(f"`{col}`:\n\n" + md_table(["value", "customers", "share"], rows))
            if col == "club_member_status":
                seen = {r[0] for r in rows if r[0] is not None}
                ok = seen == ASSUMED_CLUB
                out.append(
                    f"Glossary assumes {sorted(ASSUMED_CLUB)}; observed non-null values {sorted(seen)}. "
                    f"**matches assumption: {'yes' if ok else 'no'}**"
                )
        fn = self.one("SELECT avg((FN IS NULL)::INT), avg((Active IS NULL)::INT) FROM customers")
        out.append(f"Null share of `FN`: **{pct(fn[0])}**; of `Active`: **{pct(fn[1])}**.")
        return "\n\n".join(out)

    def articles(self) -> str:
        cols = ["index_group_name", "product_group_name", "garment_group_name", "department_name", "colour_group_name"]
        sel = ", ".join(f"count(DISTINCT {c})" for c in cols)
        card = self.one(f"SELECT {sel} FROM articles")
        out = md_table(["column", "distinct values"], [[c, n] for c, n in zip(cols, card)])
        nd = self.one("SELECT avg((detail_desc IS NULL)::INT) FROM articles")[0]
        out += f"\n\n`detail_desc` null share: **{pct(nd)}**."
        first = self.q(
            "WITH f AS (SELECT a.article_id, min(t.t_dat) d FROM articles a LEFT JOIN transactions t USING (article_id) GROUP BY 1) "
            f"SELECT CASE WHEN d IS NULL THEN 'never sold' "
            f"WHEN d < DATE '{hm_schema.DATA_START}' + INTERVAL {LAUNCH_WARMUP_WEEKS * 7} DAY THEN 'first {LAUNCH_WARMUP_WEEKS} weeks (excluded, BR08)' "
            f"WHEN d < DATE '{hm_schema.DATA_START}' + INTERVAL 182 DAY THEN 'weeks {LAUNCH_WARMUP_WEEKS + 1}-26' "
            f"WHEN d < DATE '{hm_schema.DATA_START}' + INTERVAL 364 DAY THEN 'weeks 27-52' ELSE 'week 53 or later' END b, count(*) "
            "FROM f GROUP BY 1"
        )
        n = sum(r[1] for r in first)
        order = [f"first {LAUNCH_WARMUP_WEEKS} weeks (excluded, BR08)", f"weeks {LAUNCH_WARMUP_WEEKS + 1}-26", "weeks 27-52", "week 53 or later", "never sold"]
        d = dict(first)
        out += "\n\nArticles by first-sale week since the data start:\n\n" + md_table(
            ["first sale", "articles", "share"], [[b, d.get(b, 0), pct(d.get(b, 0) / n)] for b in order]
        )
        return out

    def new_customers(self) -> str:
        rows = self.q(
            "WITH f AS (SELECT min(t_dat) d FROM transactions GROUP BY customer_id) "
            "SELECT strftime(date_trunc('month', d), '%Y-%m'), count(*) FROM f GROUP BY 1 ORDER BY 1"
        )
        before, after = self.one(
            "WITH f AS (SELECT min(t_dat) d FROM transactions GROUP BY customer_id) "
            f"SELECT count(*) FILTER (WHERE d < DATE '{NEW_CUSTOMER_START}'), count(*) FILTER (WHERE d >= DATE '{NEW_CUSTOMER_START}') FROM f"
        )
        out = md_table(
            ["first purchase", "customers"],
            [[f"before {NEW_CUSTOMER_START} (warm-up, BR03)", before], [f"{NEW_CUSTOMER_START} or later", after]],
        )
        out += "\n\nFirst-purchase month counts:\n\n" + md_table(["month", "customers"], [list(r) for r in rows])
        return out

    def keys(self) -> str:
        oc = self.one("SELECT count(*) FROM transactions t WHERE NOT EXISTS (SELECT 1 FROM customers c WHERE c.customer_id = t.customer_id)")[0]
        oa = self.one("SELECT count(*) FROM transactions t WHERE NOT EXISTS (SELECT 1 FROM articles a WHERE a.article_id = t.article_id)")[0]
        out = f"Orphan keys: transactions with unknown customer **{oc:,}**; with unknown article **{oa:,}**.\n\n"
        rows = []
        for t in ("transactions", "articles"):
            for ln, n in self.q(f"SELECT length(article_id), count(*) FROM {t} GROUP BY 1 ORDER BY 1"):
                rows.append([t, ln, n])
        out += "`article_id` text length (leading zeros kept; expected 10 everywhere):\n\n" + md_table(["table", "length", "rows"], rows)
        lz = self.one("SELECT count(*) FROM articles WHERE article_id LIKE '0%'")[0]
        return out + f"\n\nArticles whose id starts with `0`: **{lz:,}**."


def build_section(source: str, data_dir: Path, title: str | None) -> str:
    p = Profiler(data_dir)
    default_title = SOURCES[source][1]
    weekly_md, means = p.weekly()
    parts = [
        f"## {title or default_title}",
        f"Generated {date.today().isoformat()} by `scripts/profile_data.py --source {source}`. "
        + ("**Synthetic data: no real H&M rows.** " if source == "sample" else "")
        + "Aggregates only. Hashes (truncated): " + "; ".join(short_hashes(source, data_dir)) + ".",
        "### Row counts and date range\n\n" + p.counts(),
        "### Channel split\n\n" + p.channel_split(),
        "### Weekly lines (ISO weeks)\n\n" + weekly_md,
        "### BR05 channel mapping verdict\n\n" + p.br05(means),
        "### Duplicate lines\n\n" + p.duplicates(),
        "### Price distribution (price index)\n\n" + p.price(),
        "### Customer activity\n\n" + p.customers(),
        "### Age (BR07)\n\n" + p.age(),
        "### Club status, news frequency, FN/Active\n\n" + p.categorical(),
        "### Articles\n\n" + p.articles(),
        "### New customers (BR03 warm-up)\n\n" + p.new_customers(),
        "### Keys and ids\n\n" + p.keys(),
    ]
    return "\n\n".join(parts) + "\n"


def inject(out: Path, source: str, section: str) -> None:
    start, end = f"<!-- profile:{source}:start -->", f"<!-- profile:{source}:end -->"
    block = f"{start}\n{section}{end}"
    text = out.read_text(encoding="utf-8") if out.is_file() else ""
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    if pat.search(text):
        text = pat.sub(lambda _m: block, text, count=1)
    else:
        text = (text.rstrip() + "\n\n" if text.strip() else "") + block + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", choices=sorted(SOURCES), required=True)
    ap.add_argument("--dir", type=Path, help="override the Parquet directory")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--section-title")
    a = ap.parse_args(argv)
    data_dir = a.dir or SOURCES[a.source][0]
    if not data_dir.is_dir():
        print(f"error: {data_dir} not found", file=sys.stderr)
        return 1
    section = build_section(a.source, data_dir, a.section_title)
    inject(a.out, a.source, section)
    sys.stdout.buffer.write(section.encode("utf-8"))
    print(f"\n[wrote section '{a.source}' to {a.out}]", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
