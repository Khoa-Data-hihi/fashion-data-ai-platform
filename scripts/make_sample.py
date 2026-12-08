"""Generate the committed, FULLY SYNTHETIC H&M-shaped sample in warehouse/data/sample/.

Everything is invented from random draws and templates. No real H&M row is used or derived.
Deterministic for a given seed (numpy Generator). Output matches the bronze contract in hm_schema.

    uv run scripts/make_sample.py [--seed 42] [--customers 5000] [--articles 2000] [--lines 200000]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hm_schema

GENERATOR_VERSION = 1
START = np.datetime64(hm_schema.DATA_START, "D")
END = np.datetime64(hm_schema.AS_OF_DATE, "D")
N_DAYS = int((END - START).astype(int)) + 1  # inclusive

COVID_START = date(2020, 3, 16)
COVID_END = date(2020, 6, 1)  # inclusive
GROUPS = ["Ladieswear", "Divided", "Menswear", "Sport", "Baby/Children"]  # sampling order
INDEX_GROUP_NO = {"Ladieswear": 1, "Baby/Children": 2, "Menswear": 3, "Sport": 4, "Divided": 5}
INDEX = {  # code -> (index_name, index_group_name)
    "A": ("Ladieswear", "Ladieswear"),
    "B": ("Lingeries/Tights", "Ladieswear"),
    "C": ("Ladies Accessories", "Ladieswear"),
    "D": ("Menswear", "Menswear"),
    "G": ("Divided", "Divided"),
    "H": ("Sport", "Sport"),
    "I": ("Children Sizes 92-140", "Baby/Children"),
    "J": ("Baby Sizes 50-98", "Baby/Children"),
}
SECTIONS = {
    "A": ["Womens Everyday Basics", "Womens Trend", "Womens Tailoring", "Womens Casual"],
    "B": ["Womens Lingerie", "Womens Nightwear and Socks"],
    "C": ["Womens Accessories", "Womens Shoes"],
    "D": ["Mens Everyday Basics", "Mens Trend", "Mens Outerwear"],
    "G": ["Divided Basics", "Divided Trend", "Divided Collection"],
    "H": ["Ladies Sport", "Mens Sport"],
    "I": ["Girls Everyday", "Boys Everyday", "Kids Outerwear"],
    "J": ["Baby Essentials", "Baby Outerwear"],
}
# (index, product_type, product_group, garment_group, department, price_lo, price_hi, season, weight)
CATALOG = [
    ("A", "Trousers", "Garment Lower body", "Trousers", "Ladies Trousers", 0.017, 0.085, "all", 10),
    ("A", "Dress", "Garment Full body", "Dresses Ladies", "Ladies Dresses", 0.025, 0.12, "summer", 10),
    ("A", "Sweater", "Garment Upper body", "Knitwear", "Ladies Knitwear", 0.02, 0.1, "winter", 8),
    ("A", "Blouse", "Garment Upper body", "Blouses", "Ladies Blouses", 0.017, 0.07, "summer", 7),
    ("A", "T-shirt", "Garment Upper body", "Jersey Basic", "Ladies Jersey", 0.008, 0.03, "summer", 8),
    ("A", "Skirt", "Garment Lower body", "Skirts", "Ladies Skirts", 0.017, 0.07, "summer", 5),
    ("A", "Coat", "Garment Upper body", "Outdoor", "Ladies Outerwear", 0.06, 0.3, "winter", 4),
    ("A", "Jacket", "Garment Upper body", "Jackets", "Ladies Outerwear", 0.04, 0.17, "all", 5),
    ("A", "Cardigan", "Garment Upper body", "Knitwear", "Ladies Knitwear", 0.025, 0.08, "winter", 4),
    ("A", "Shorts", "Garment Lower body", "Shorts", "Ladies Shorts", 0.012, 0.05, "summer", 4),
    ("B", "Bra", "Underwear", "Under-, Nightwear", "Ladies Lingerie", 0.012, 0.06, "all", 6),
    ("B", "Underwear bottom", "Underwear", "Under-, Nightwear", "Ladies Lingerie", 0.005, 0.03, "all", 6),
    ("B", "Socks", "Socks & Tights", "Socks and Tights", "Ladies Hosiery", 0.003, 0.012, "winter", 5),
    ("B", "Leggings/Tights", "Socks & Tights", "Socks and Tights", "Ladies Hosiery", 0.008, 0.03, "winter", 4),
    ("B", "Pyjama set", "Nightwear", "Under-, Nightwear", "Ladies Nightwear", 0.02, 0.06, "winter", 2),
    ("C", "Bag", "Accessories", "Accessories", "Ladies Bags", 0.02, 0.12, "all", 4),
    ("C", "Scarf", "Accessories", "Accessories", "Ladies Scarves", 0.01, 0.05, "winter", 3),
    ("C", "Beanie", "Accessories", "Accessories", "Ladies Hats", 0.008, 0.035, "winter", 3),
    ("C", "Earring", "Accessories", "Accessories", "Ladies Jewellery", 0.005, 0.025, "all", 4),
    ("C", "Sunglasses", "Accessories", "Accessories", "Ladies Sunwear", 0.01, 0.04, "summer", 2),
    ("C", "Sandals", "Shoes", "Shoes", "Ladies Shoes", 0.03, 0.12, "summer", 3),
    ("C", "Boots", "Shoes", "Shoes", "Ladies Shoes", 0.05, 0.2, "winter", 2),
    ("D", "Trousers", "Garment Lower body", "Trousers", "Mens Trousers", 0.017, 0.085, "all", 9),
    ("D", "Shirt", "Garment Upper body", "Shirts", "Mens Shirts", 0.017, 0.07, "all", 8),
    ("D", "T-shirt", "Garment Upper body", "Jersey Basic", "Mens Jersey", 0.008, 0.035, "summer", 9),
    ("D", "Sweater", "Garment Upper body", "Knitwear", "Mens Knitwear", 0.02, 0.1, "winter", 7),
    ("D", "Jacket", "Garment Upper body", "Jackets", "Mens Outerwear", 0.05, 0.25, "winter", 5),
    ("D", "Shorts", "Garment Lower body", "Shorts", "Mens Shorts", 0.012, 0.05, "summer", 5),
    ("D", "Boxer briefs", "Underwear", "Under-, Nightwear", "Mens Underwear", 0.008, 0.03, "all", 4),
    ("D", "Socks", "Socks & Tights", "Socks and Tights", "Mens Hosiery", 0.003, 0.012, "all", 3),
    ("G", "Hoodie", "Garment Upper body", "Jersey Fancy", "Divided Jersey", 0.02, 0.06, "winter", 9),
    ("G", "T-shirt", "Garment Upper body", "Jersey Basic", "Divided Jersey", 0.008, 0.03, "summer", 10),
    ("G", "Jeans", "Garment Lower body", "Trousers Denim", "Divided Denim", 0.025, 0.07, "all", 10),
    ("G", "Dress", "Garment Full body", "Dresses Ladies", "Divided Dresses", 0.02, 0.07, "summer", 6),
    ("G", "Top", "Garment Upper body", "Jersey Fancy", "Divided Jersey", 0.01, 0.04, "summer", 8),
    ("G", "Shorts", "Garment Lower body", "Shorts", "Divided Shorts", 0.01, 0.04, "summer", 5),
    ("G", "Jacket", "Garment Upper body", "Jackets", "Divided Outerwear", 0.04, 0.15, "winter", 4),
    ("H", "Sport leggings", "Garment Lower body", "Sport Bottoms", "Sport Bottoms", 0.02, 0.06, "all", 8),
    ("H", "Sport top", "Garment Upper body", "Sport Tops", "Sport Tops", 0.015, 0.05, "all", 8),
    ("H", "Sport shorts", "Garment Lower body", "Sport Bottoms", "Sport Bottoms", 0.012, 0.04, "summer", 5),
    ("H", "Sport jacket", "Garment Upper body", "Sport Outerwear", "Sport Outerwear", 0.04, 0.12, "winter", 4),
    ("H", "Swimsuit", "Swimwear", "Swimwear", "Sport Swim", 0.02, 0.06, "summer", 4),
    ("H", "Sport bra", "Underwear", "Sport Tops", "Sport Tops", 0.015, 0.045, "all", 4),
    ("I", "T-shirt", "Garment Upper body", "Jersey Basic", "Kids Jersey", 0.006, 0.02, "summer", 8),
    ("I", "Trousers", "Garment Lower body", "Trousers", "Kids Bottoms", 0.01, 0.04, "all", 8),
    ("I", "Dress", "Garment Full body", "Dresses Kids", "Kids Dresses", 0.012, 0.05, "summer", 5),
    ("I", "Sweater", "Garment Upper body", "Knitwear", "Kids Knitwear", 0.012, 0.045, "winter", 6),
    ("I", "Pyjama set", "Nightwear", "Under-, Nightwear", "Kids Nightwear", 0.012, 0.04, "all", 3),
    ("I", "Swimwear set", "Swimwear", "Swimwear", "Kids Swim", 0.01, 0.035, "summer", 3),
    ("J", "Bodysuit", "Garment Full body", "Baby Essentials", "Baby Basics", 0.005, 0.02, "all", 6),
    ("J", "Sleepsuit", "Garment Full body", "Baby Essentials", "Baby Basics", 0.01, 0.03, "winter", 4),
    ("J", "Baby trousers", "Garment Lower body", "Baby Essentials", "Baby Basics", 0.008, 0.03, "all", 4),
    ("J", "Baby hat", "Accessories", "Accessories", "Baby Accessories", 0.004, 0.015, "winter", 2),
]
COLOURS = [  # (name, master, value_id, value_name, weight)
    ("Black", "Black", 1, "Dark", 22),
    ("White", "White", 2, "Light", 10),
    ("Off White", "White", 2, "Light", 5),
    ("Light Grey", "Grey", 2, "Light", 3),
    ("Dark Grey", "Grey", 1, "Dark", 5),
    ("Dark Blue", "Blue", 1, "Dark", 12),
    ("Light Blue", "Blue", 2, "Light", 5),
    ("Blue", "Blue", 4, "Medium Dusty", 4),
    ("Red", "Red", 5, "Bright", 3),
    ("Dark Red", "Red", 1, "Dark", 2),
    ("Dark Green", "Green", 1, "Dark", 3),
    ("Green", "Green", 4, "Medium Dusty", 2),
    ("Beige", "Beige", 3, "Dusty Light", 6),
    ("Light Beige", "Beige", 2, "Light", 3),
    ("Pink", "Pink", 5, "Bright", 3),
    ("Light Pink", "Pink", 2, "Light", 3),
    ("Yellow", "Yellow", 5, "Bright", 1),
    ("Brown", "Brown", 4, "Medium Dusty", 2),
]
MASTERS = ["Black", "White", "Grey", "Blue", "Red", "Green", "Beige", "Pink", "Yellow", "Brown"]
APPEARANCES = [(1, "Solid", 62), (2, "Stripe", 8), (3, "All over pattern", 10), (4, "Melange", 8),
               (5, "Denim", 2), (6, "Check", 10)]  # fmt: skip
NAMES = ["Mina", "Tilda", "Oskar", "Luna", "Ravi", "Nova", "Elio", "Saga", "Kai", "Iris", "Bram", "Lotta",
         "Zane", "Alma", "Rex", "Yuna", "Otto", "Maja", "Finn", "Cleo"]  # fmt: skip
FABRICS = ["soft organic cotton", "stretch jersey", "a wool blend", "woven twill", "recycled polyester",
           "fine-knit cotton", "washed denim", "a viscose blend", "brushed fleece", "lightweight linen blend"]  # fmt: skip
FEATURES = ["a relaxed fit", "an elasticated waist", "a ribbed hem", "a zip at the front", "two side pockets",
            "a button placket", "a drawstring hood", "lined interior", "a tapered leg", "a round neckline"]  # fmt: skip
OPENERS = ["{pt} in {fab} with {feat}.", "Regular-fit {pt} made from {fab}, with {feat}.",
           "Everyday {pt} in {fab}. Features {feat} and a clean finish.", "{pt} in {fab} with {feat}."]  # fmt: skip

# customer index-group affinity, order = GROUPS
AFFINITY = {
    "F": [[.30, .45, .01, .18, .06], [.45, .25, .01, .15, .14], [.55, .10, .01, .10, .24],
          [.62, .05, .01, .10, .22], [.72, .03, .01, .07, .17]],
    "M": [[.02, .40, .38, .18, .02], [.02, .20, .55, .18, .05], [.01, .08, .62, .12, .17],
          [.01, .04, .74, .12, .09], [.01, .02, .85, .06, .06]],
}  # fmt: skip
P_ONLINE_BASE = [0.22, 0.40, 0.28, 0.46, 0.27]  # per dominant group, order = GROUPS
P_ONLINE_AGE = [0.06, 0.04, -0.03, -0.05, -0.06]  # per age band (BR07)
COVID_CONVERT = [0.15, 0.27, 0.15, 0.27, 0.15]  # share of dropped store visits that go online
LINES_PER_VISIT_P = [0.45, 0.27, 0.14, 0.08, 0.04, 0.02]
MEAN_LINES = float(np.dot(np.arange(1, 7), LINES_PER_VISIT_P))
DUP_SELECT = 0.024  # share of lines that get 1-2 extra identical copies (~3% extra rows)


def _band(age: np.ndarray) -> np.ndarray:
    return np.digitize(age, [25, 35, 45, 55])


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ----------------------------------------------------------------------------------------------- articles
def build_articles(rng: np.random.Generator, n: int):
    """Return (table, meta) where meta holds numpy arrays aligned with article rows."""
    share = {"A": .27, "B": .09, "C": .08, "D": .14, "G": .16, "H": .10, "I": .12, "J": .04}
    w_cat = np.array([c[8] * share[c[0]] / sum(x[8] for x in CATALOG if x[0] == c[0]) for c in CATALOG])
    w_cat /= w_cat.sum()
    names_no: dict[str, dict[str, int]] = {k: {} for k in ("dept", "section", "ggroup", "ptype")}

    def no(kind: str, name: str, base: int) -> int:
        d = names_no[kind]
        if name not in d:
            d[name] = base + len(d)
        return d[name]

    pcodes = rng.choice(np.arange(100000, 999999), size=n, replace=False)
    colour_w = np.array([c[4] for c in COLOURS], float)
    colour_w /= colour_w.sum()
    colour_names = [c[0] for c in COLOURS]
    app_w = np.array([a[2] for a in APPEARANCES], float)
    app_w /= app_w.sum()

    rows: list[dict] = []
    pi = 0
    while len(rows) < n:
        ci = int(rng.choice(len(CATALOG), p=w_cat))
        idx, ptype, pgroup, ggroup, dept, lo, hi, season, _w = CATALOG[ci]
        section = SECTIONS[idx][int(rng.integers(len(SECTIONS[idx])))]
        nvar = min(int(rng.geometric(0.55)), 5, n - len(rows))
        pcode = int(pcodes[pi])
        pi += 1
        pname = f"{NAMES[int(rng.integers(len(NAMES)))]} {ptype.lower()}"
        base = float(np.exp(rng.uniform(np.log(lo), np.log(hi))))
        fab = FABRICS[int(rng.integers(len(FABRICS)))]
        feat = FEATURES[int(rng.integers(len(FEATURES)))]
        desc = OPENERS[int(rng.integers(len(OPENERS)))].format(pt=ptype, fab=fab, feat=feat)
        desc = desc[0].upper() + desc[1:]
        has_desc = rng.random() > 0.03
        app = APPEARANCES[int(rng.choice(len(APPEARANCES), p=app_w))]
        colours = rng.choice(len(COLOURS), size=nvar, replace=False, p=colour_w)
        iname, grp = INDEX[idx]
        for v, cidx in enumerate(colours, start=1):
            cname, master, vid, vname, _ = COLOURS[int(cidx)]
            rows.append({
                "article_id": f"{pcode * 1000 + v:010d}",
                "product_code": pcode,
                "prod_name": pname,
                "product_type_no": no("ptype", ptype, 250),
                "product_type_name": ptype,
                "product_group_name": pgroup,
                "graphical_appearance_no": 1010000 + app[0],
                "graphical_appearance_name": app[1],
                "colour_group_code": 1 + colour_names.index(cname),
                "colour_group_name": cname,
                "perceived_colour_value_id": vid,
                "perceived_colour_value_name": vname,
                "perceived_colour_master_id": 1 + MASTERS.index(master),
                "perceived_colour_master_name": master,
                "department_no": no("dept", dept, 1500),
                "department_name": dept,
                "index_code": idx,
                "index_name": iname,
                "index_group_no": INDEX_GROUP_NO[grp],
                "index_group_name": grp,
                "section_no": no("section", section, 10),
                "section_name": section,
                "garment_group_no": no("ggroup", ggroup, 1000),
                "garment_group_name": ggroup,
                "detail_desc": desc if has_desc else None,
                "_base": base,
                "_grp": GROUPS.index(grp),
                "_season": season,
            })
    rows.sort(key=lambda r: r["article_id"])
    n = len(rows)
    schema = hm_schema.PYARROW_SCHEMAS["articles"]
    table = pa.table({c: pa.array([r[c] for r in rows], type=schema.field(c).type)
                      for c in hm_schema.COLUMNS["articles"]}, schema=schema)  # fmt: skip
    # launch days: ~30% in the first 8 weeks (half pre-existing at day 0), the rest to mid-2020
    early = rng.random(n) < 0.30
    last = int((np.datetime64("2020-06-30", "D") - START).astype(int))
    launch = np.where(
        early,
        np.where(rng.random(n) < 0.5, 0, rng.integers(0, 56, n)),
        rng.integers(56, last, n),
    )
    meta = {
        "base": np.array([r["_base"] for r in rows]),
        "grp": np.array([r["_grp"] for r in rows]),
        "season": np.array([r["_season"] for r in rows]),
        "launch": launch.astype(int),
        "pop": rng.lognormal(0.0, 1.1, n),
    }
    return table, meta


# ---------------------------------------------------------------------------------------------- customers
def build_customers(rng: np.random.Generator, n: int):
    ids = [_sha(f"sample-customer-{i}") for i in range(n)]
    comp = rng.choice(4, size=n, p=[0.30, 0.28, 0.25, 0.17])
    age = rng.normal(np.array([24, 35, 48, 62])[comp], np.array([5, 8, 9, 8])[comp]).round()
    age = np.clip(age, 16, 80).astype(int)
    female = rng.random(n) < 0.72
    fnf = rng.choice(["NONE", "Regularly", "Monthly", None], size=n, p=[0.62, 0.35, 0.015, 0.015])
    fn = np.where(np.isin(fnf, ["Regularly", "Monthly"]) & (rng.random(n) < 0.97), 1.0, np.nan)
    fn = np.where(rng.random(n) < 0.01, 1.0, fn)
    active = np.where(rng.random(n) < 0.65, 1.0, np.nan)
    club = rng.choice(["ACTIVE", "PRE-CREATE", "LEFT CLUB", None], size=n, p=[0.915, 0.075, 0.004, 0.006])
    n_regions = 400
    region = np.minimum(rng.zipf(1.4, n) - 1, n_regions - 1)
    regions = [_sha(f"sample-region-{r}") for r in range(n_regions)]
    age_null = rng.random(n) < 0.015
    s = hm_schema.PYARROW_SCHEMAS["customers"]
    table = pa.table({
        "customer_id": pa.array(ids, type=pa.string()),
        "FN": pa.array(fn, type=pa.float64(), from_pandas=True),
        "Active": pa.array(active, type=pa.float64(), from_pandas=True),
        "club_member_status": pa.array(club.tolist(), type=pa.string()),
        "fashion_news_frequency": pa.array(fnf.tolist(), type=pa.string()),
        "age": pa.array(age.astype(np.int32), type=pa.int32(), mask=age_null),
        "postal_code": pa.array([regions[r] for r in region], type=pa.string()),
    }, schema=s)  # fmt: skip
    band = _band(age)
    aff = np.where(female[:, None], np.array(AFFINITY["F"])[band], np.array(AFFINITY["M"])[band])
    vec = np.array([rng.dirichlet(a * 6 + 1e-3) for a in aff])
    dom = vec.argmax(1)
    p_on = np.array(P_ONLINE_BASE)[dom] + np.array(P_ONLINE_AGE)[band]
    p_on = np.where((dom == 0) & np.isin(band, [2, 3]), p_on * 0.65, p_on)
    meta = {"ids": ids, "vec": vec, "dom": dom, "p_on": np.clip(p_on, 0.03, 0.9), "band": band}
    return table, meta


# -------------------------------------------------------------------------------------------- transactions
def _day_index(d: date) -> int:
    return (d - date.fromisoformat(hm_schema.DATA_START)).days


def _day_weights() -> np.ndarray:
    base = date.fromisoformat(hm_schema.DATA_START)
    dow_w = np.array([0.9, 0.9, 0.95, 1.0, 1.15, 1.35, 1.1])
    w = np.empty(N_DAYS)
    for i in range(N_DAYS):
        d = base + timedelta(days=i)
        x = dow_w[d.weekday()]
        if d.month == 12 and d.day <= 24:
            x *= 1 + 0.6 * d.day / 24
        if d.month == 12 and d.day == 25:
            x *= 0.15
        if d.month == 1 and d.day == 1:
            x *= 0.4
        if (d.month, d.day) in ((11, 23), (11, 29)) and d.year in (2018, 2019):
            x *= 1.8
        if date(d.year, 7, 1) <= d <= date(d.year, 8, 15):
            x *= 1.2  # summer sale
        w[i] = x
    return w


def _store_keep(rng: np.random.Generator) -> np.ndarray:
    """Share of store visits that still happen, per day (COVID closure then partial recovery)."""
    keep = np.ones(N_DAYS)
    a, b = _day_index(COVID_START), _day_index(COVID_END)
    for wk in range(a, b + 1, 7):
        keep[wk : min(wk + 7, b + 1)] = 0.33 + rng.uniform(-0.04, 0.04)
    keep[a : a + 7] = np.maximum(keep[a : a + 7], 0.42)  # closure ramps in during the first week
    keep[b + 1 :] = 0.5 + 0.35 * (np.arange(b + 1, N_DAYS) - (b + 1)) / (N_DAYS - b - 2)
    return keep


def build_transactions(rng, n_lines, cmeta, ameta):
    n_cust = len(cmeta["ids"])
    dayw = _day_weights()
    cum = np.cumsum(dayw) / dayw.sum()
    before = cum - dayw / dayw.sum()
    keep = _store_keep(rng)
    a_cov, b_cov = _day_index(COVID_START), _day_index(COVID_END)
    days = np.arange(N_DAYS)
    conv_mult = np.where(days < a_cov, 0.0, np.where(days <= b_cov, 1.0, 0.4))

    def sample_days(lo_day: np.ndarray) -> np.ndarray:
        u = before[lo_day] + rng.random(len(lo_day)) * (1.0 - before[lo_day])
        return np.minimum(np.searchsorted(cum, u, side="right"), N_DAYS - 1)

    # first purchase day: 45% already customers at the start, others spread over the period
    first = np.minimum(sample_days(np.zeros(n_cust, int)), N_DAYS - 15)
    old = rng.random(n_cust) < 0.45
    first = np.where(old, rng.integers(0, 56, n_cust), first)
    remaining = (N_DAYS - first) / N_DAYS

    # visit counts: ~35% light (1-3 visits), the rest heavy-tailed
    target_visits = n_lines / (MEAN_LINES * (1 + DUP_SELECT * 1.3)) * 1.08  # 1.08 offsets COVID thinning
    light = rng.random(n_cust) < 0.35
    g = rng.gamma(0.8, 1.0, n_cust) * remaining
    scale = max((target_visits - 1.7 * light.sum() - (~light).sum()) / max(g[~light].sum(), 1e-9), 0.01)
    visits = np.where(light, 1 + rng.poisson(0.7, n_cust), 1 + rng.poisson(g * scale))
    v_cust = np.repeat(np.arange(n_cust), visits)
    first_flag = np.r_[True, v_cust[1:] != v_cust[:-1]]
    v_day = np.where(first_flag, first[v_cust], sample_days(first[v_cust]))

    # channel assignment + COVID thinning / displacement of store visits
    ch = np.where(rng.random(len(v_cust)) < cmeta["p_on"][v_cust], 2, 1)
    u = rng.random(len(v_cust))
    k = keep[v_day]
    store = ch == 1
    conv = np.array(COVID_CONVERT)[cmeta["dom"][v_cust]] * conv_mult[v_day]
    moved = store & (u >= k) & (u < k + (1 - k) * conv)
    dropped = store & (u >= k) & ~moved
    ch = np.where(moved, 2, ch)
    ok = ~dropped
    v_cust, v_day, ch = v_cust[ok], v_day[ok], ch[ok]

    # lines
    n_per = rng.choice(np.arange(1, 7), size=len(v_cust), p=LINES_PER_VISIT_P)
    l_cust = np.repeat(v_cust, n_per)
    l_day = np.repeat(v_day, n_per)
    l_ch = np.repeat(ch, n_per)
    cvec = np.cumsum(cmeta["vec"], axis=1)[l_cust]
    l_grp = np.minimum((rng.random(len(l_cust))[:, None] > cvec).sum(1), len(GROUPS) - 1)

    # article choice per (week block, index group): seasonality, launches, novelty boost
    l_art = np.empty(len(l_cust), dtype=np.int64)
    block = l_day // 7
    ng = len(GROUPS)
    key = block * ng + l_grp
    order = np.argsort(key, kind="stable")
    bounds = np.searchsorted(key[order], np.arange((int(block.max()) + 2) * ng + 1))
    for b in np.unique(block):
        mid = START + np.timedelta64(int(b * 7 + 3), "D")
        doy = int((mid - mid.astype("datetime64[Y]")).astype(int))
        s_sum = (1 + np.cos(2 * np.pi * (doy - 196) / 365.0)) / 2
        sf = np.select([ameta["season"] == "summer", ameta["season"] == "winter"],
                       [0.2 + 1.6 * s_sum, 0.2 + 1.6 * (1 - s_sum)], 1.0)  # fmt: skip
        age_days = int(b * 7 + 6) - ameta["launch"]
        w_all = ameta["pop"] * sf * (1 + 1.5 * np.exp(-np.clip(age_days, 0, None) / 21.0))
        for gi in range(ng):
            lo, hi = bounds[b * ng + gi], bounds[b * ng + gi + 1]
            if hi <= lo:
                continue
            members = np.where(ameta["grp"] == gi)[0]
            w = np.where(age_days[members] >= 0, w_all[members], 0.0)
            if w.sum() <= 0:
                w = ameta["pop"][members]
            c = np.cumsum(w) / w.sum()
            pick = np.minimum(np.searchsorted(c, rng.random(hi - lo), side="right"), len(members) - 1)
            l_art[order[lo:hi]] = members[pick]

    # prices: article base price x discrete discount; more discounting during sales
    dts = START + l_day.astype("timedelta64[D]")
    month = dts.astype("datetime64[M]").astype(int) % 12 + 1
    dom = (dts - dts.astype("datetime64[M]")).astype(int) + 1
    sale = ((month == 7) | ((month == 8) & (dom <= 15)) | ((month == 12) & (dom >= 27))
            | ((month == 1) & (dom <= 20)))  # fmt: skip
    disc_vals = np.array([1.0, 0.95, 0.9, 0.8, 0.7, 0.5])
    cn = np.cumsum([0.86, 0.04, 0.04, 0.03, 0.02, 0.01])
    cs = np.cumsum([0.45, 0.05, 0.12, 0.16, 0.14, 0.08])
    r = rng.random(len(l_art))
    di = np.where(sale, np.searchsorted(cs, r), np.searchsorted(cn, r)).clip(0, 5)
    price = np.maximum(ameta["base"][l_art] * disc_vals[di], 0.001)

    # duplicate identical lines (real units): 1-2 extra copies of ~2.4% of lines
    sel = np.where(rng.random(len(l_art)) < DUP_SELECT)[0]
    copies = np.where(rng.random(len(sel)) < 0.7, 1, 2)
    rep = np.concatenate([np.arange(len(l_art)), np.repeat(sel, copies)])
    l_cust, l_day, l_ch, l_art, price = l_cust[rep], l_day[rep], l_ch[rep], l_art[rep], price[rep]

    o = np.lexsort((l_ch, l_art, l_cust, l_day))
    return l_cust[o], l_day[o], l_ch[o], l_art[o], price[o]


def generate(n_customers=5000, n_articles=2000, n_lines=200_000, seed=42) -> dict[str, pa.Table]:
    rng = np.random.default_rng(seed)
    articles, ameta = build_articles(rng, n_articles)
    customers, cmeta = build_customers(rng, n_customers)
    l_cust, l_day, l_ch, l_art, price = build_transactions(rng, n_lines, cmeta, ameta)
    s = hm_schema.PYARROW_SCHEMAS["transactions"]
    tx = pa.table({
        "t_dat": pa.array(START + l_day.astype("timedelta64[D]"), type=pa.date32()),
        "customer_id": pa.array(cmeta["ids"], type=pa.string()).take(pa.array(l_cust)),
        "article_id": articles.column("article_id").combine_chunks().take(pa.array(l_art)),
        "price": pa.array(price, type=pa.float64()),
        "sales_channel_id": pa.array(l_ch.astype(np.int32), type=pa.int32()),
    }, schema=s)  # fmt: skip
    return {"transactions": tx, "customers": customers, "articles": articles}


# ----------------------------------------------------------------------------------------------- helpers
def table_hash(t: pa.Table) -> str:
    """Content hash of a table (Arrow IPC bytes), independent of Parquet writer details."""
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, t.schema) as w:
        w.write_table(t.combine_chunks())
    return hashlib.sha256(sink.getvalue().to_pybytes()).hexdigest()


def weekly_channel_counts(tx: pa.Table) -> tuple[np.ndarray, dict[int, np.ndarray]]:
    """Monday-based week number -> line counts per channel (weeks run first..last, zeros included)."""
    d = tx.column("t_dat").combine_chunks().cast(pa.int32()).to_numpy()
    wk = (d + 3) // 7  # 1970-01-01 is a Thursday
    ch = tx.column("sales_channel_id").to_numpy()
    weeks = np.arange(wk.min(), wk.max() + 1)
    return weeks, {c: np.bincount(wk[ch == c] - wk.min(), minlength=len(weeks)) for c in (1, 2)}


def covid_effect(tx: pa.Table) -> dict:
    weeks, counts = weekly_channel_counts(tx)
    w0 = (COVID_START.toordinal() - date(1970, 1, 1).toordinal() + 3) // 7
    pre = (weeks >= w0 - 8) & (weeks < w0)
    win = (weeks >= w0) & (weeks < w0 + 11)
    out = {}
    for c, name in ((1, "store"), (2, "online")):
        out[f"{name}_weekly_mean_pre8w"] = round(float(counts[c][pre].mean()), 1)
        out[f"{name}_weekly_mean_closure"] = round(float(counts[c][win].mean()), 1)
        out[f"{name}_ratio"] = round(out[f"{name}_weekly_mean_closure"] / out[f"{name}_weekly_mean_pre8w"], 3)
    return out


README = """# Synthetic sample dataset

**This dataset is fully synthetic. It contains no real H&M data.** Every customer, article and
transaction was invented by `scripts/make_sample.py` from random draws and text templates; no real
H&M row was used, copied or derived. It only mimics the *shape* (columns, types, quirks) of the
H&M Personalized Fashion Recommendations data so CI, tests and demos run without a Kaggle account.

## Regenerate

```bash
uv run scripts/make_sample.py --seed {seed}
```

Deterministic for a given seed and library versions (numpy Generator). Flags: `--customers`,
`--articles`, `--lines`, `--out`.

## Files and row counts

| File | Rows | Size (KB) |
|---|---:|---:|
{rows}

Columns and types follow the bronze contract in `scripts/hm_schema.py`. Parquet is zstd-compressed.
Date range: {dmin} to {dmax} (as-of date {asof}). Hashes: see `sample_manifest.json`.

## Patterns baked in

- **COVID store closure**: from 2020-03-16 to 2020-06-01, store (channel 1) line volume drops by about
  two thirds while online (channel 2) rises by about a third; stores recover partially afterwards.
  Measured weekly means (lines/week), 8 weeks before vs the 11 closure weeks: store {s_pre} -> {s_win}
  (x{s_r}), online {o_pre} -> {o_win} (x{o_r}).
- **Segments differ**: Sport and Divided are online-heavy; Ladieswear aged 35-54 is store-heavy and so
  drives most of the store drop (useful for root-cause analysis by index group / age band).
- **Duplicate lines**: about 3% of lines are exact repeats (same customer, day, article, price, channel),
  mimicking multiple units. They are kept on purpose.
- **Null rates**: age about 1.5% null; `FN` and `Active` are 1.0 or null; `club_member_status` and
  `fashion_news_frequency` have a few nulls; `detail_desc` about 3% null.
- **Article launches**: about 30% of articles first sell in the first 8 weeks, the rest are introduced
  progressively until mid-2020 (with a launch-week boost).
- **Seasonality**: summer / winter article mix, December peak, summer sale (July to mid-August) and
  post-Christmas sale discounts, Black Friday spikes, weekend peaks.
- **Prices**: scaled index (about 0.003 to 0.6) like the real data, times a discrete discount factor.
- **Customers**: heavy-tailed visit frequency (many 1-3 visit customers), first purchases spread over
  the period, category preferences by age band and a gender-like pattern; `article_id` is a 10-digit
  zero-padded string and `customer_id` a 64-hex sha256 of an invented label.
"""


def write_sample(out: Path, seed: int, n_customers: int, n_articles: int, n_lines: int) -> dict:
    t0 = time.time()
    tables = generate(n_customers, n_articles, n_lines, seed)
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, t in tables.items():
        p = out / hm_schema.PARQUET_FILES[name]
        pq.write_table(t, p, compression="zstd", compression_level=9)
        files[p.name] = {
            "rows": t.num_rows,
            "bytes": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
    problems = hm_schema.validate_parquet_dir(out)
    if problems:
        raise SystemExit("schema problems: " + "; ".join(problems))
    tx = tables["transactions"]
    dates = tx.column("t_dat").combine_chunks().cast(pa.int32()).to_numpy()
    epoch = date(1970, 1, 1)
    dmin, dmax = epoch + timedelta(days=int(dates.min())), epoch + timedelta(days=int(dates.max()))
    eff = covid_effect(tx)
    manifest = {
        "generator": "scripts/make_sample.py",
        "generator_version": GENERATOR_VERSION,
        "synthetic": True,
        "contains_real_hm_data": False,
        "seed": seed,
        "params": {"customers": n_customers, "articles": n_articles, "lines": n_lines},
        "date_range": {"min": dmin.isoformat(), "max": dmax.isoformat(), "as_of": hm_schema.AS_OF_DATE},
        "row_counts": {n: t.num_rows for n, t in tables.items()},
        "files": files,
        "covid_effect": eff,
        "libraries": {"numpy": np.__version__, "pyarrow": pa.__version__},
    }
    (out / "sample_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    rows = "\n".join(f"| `{f}` | {m['rows']:,} | {m['bytes'] // 1024:,} |" for f, m in files.items())
    readme = README.format(
        seed=seed, rows=rows, dmin=dmin, dmax=dmax, asof=hm_schema.AS_OF_DATE,
        s_pre=eff["store_weekly_mean_pre8w"], s_win=eff["store_weekly_mean_closure"], s_r=eff["store_ratio"],
        o_pre=eff["online_weekly_mean_pre8w"], o_win=eff["online_weekly_mean_closure"], o_r=eff["online_ratio"],
    )  # fmt: skip
    (out / "README.md").write_text(readme, encoding="utf-8")
    manifest["seconds"] = round(time.time() - t0, 1)
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--customers", type=int, default=5000)
    ap.add_argument("--articles", type=int, default=2000)
    ap.add_argument("--lines", type=int, default=200_000)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "warehouse" / "data" / "sample")
    a = ap.parse_args()
    m = write_sample(a.out, a.seed, a.customers, a.articles, a.lines)
    print(json.dumps({k: m[k] for k in ("row_counts", "date_range", "covid_effect", "seconds")}, indent=1))
    print({f: v["bytes"] for f, v in m["files"].items()})


if __name__ == "__main__":
    main()
