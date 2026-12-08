"""Corpus loaders for the two local search indexes (no network, no embeddings here).

Business corpus: one chunk per metric, glossary term, business rule, question tree, doc section, playbook section,
problem-statement question and dbt column definition. Every chunk keeps its `source` (relative path plus anchor or id)
and its `kind` (metric | term | rule | tree | doc | playbook | question | column). Aggregates and definitions only: the
docs hold no raw H&M rows and the loaders never read the transaction tables.

Product corpus: one document per article of `silver.articles` (read-only DuckDB), `article_id` kept as TEXT.

Every loader tolerates missing or partial input (a playbook being written, no dbt manifest yet): it skips what it
cannot read and never raises for an absent file.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

KINDS = ("metric", "term", "rule", "tree", "doc", "playbook", "question", "column")
MAX_CHUNK_CHARS = 1200

DOC_FILES = (("docs/problem-statement.md", "doc"), ("docs/data-discovery.md", "doc"))
DOC_GLOBS = (("docs/domains/*.md", "doc"), ("docs/playbooks/*.md", "playbook"))

PRODUCT_COLUMNS = ("article_id", "prod_name", "product_type_name", "product_group_name", "index_group_name",
                   "garment_group_name", "department_name", "colour_group_name", "perceived_colour_value_name",
                   "perceived_colour_master_name", "detail_desc")
PRODUCT_SQL = f"SELECT {', '.join(PRODUCT_COLUMNS)} FROM silver.articles ORDER BY article_id"
_ROW_EXPR = ", ".join(f"coalesce(CAST({c} AS VARCHAR), '')" for c in PRODUCT_COLUMNS)
PRODUCT_FINGERPRINT_SQL = (f"SELECT count(*), coalesce(bit_xor(hash(concat_ws('|', {_ROW_EXPR}))), 0)::VARCHAR "
                           "FROM silver.articles")


@dataclass(frozen=True)
class Chunk:
    id: str
    kind: str
    source: str
    title: str
    text: str


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def corpus_hash(items: list[tuple[str, str]]) -> str:
    """Order-independent hash of (id, text) pairs."""
    h = hashlib.sha256()
    for cid, text in sorted(items):
        h.update(cid.encode("utf-8") + b"\x00" + text_hash(text).encode("ascii") + b"\n")
    return h.hexdigest()[:16]


# ------------------------------------------------------------------------------------------ small helpers
def _read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return None


def _list(v: Any) -> list:
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [v])


def _s(v: Any) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def _join(items: Any) -> str:
    return ", ".join(_s(i) for i in _list(items) if _s(i))


def _value_text(value: Any) -> str:
    if isinstance(value, dict):
        return "; ".join(f"{k}={_s(v)}" for k, v in value.items())
    return _s(value)


def slugify(heading: str) -> str:
    """GitHub-style anchor."""
    s = re.sub(r"[`*_]", "", heading.strip().lower())
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE)
    return re.sub(r"\s", "-", s)


def _rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# ------------------------------------------------------------------------------------------ semantic YAML
def _rules(semantic_dir: Path) -> list[dict[str, Any]]:
    raw = _read_yaml(semantic_dir / "business_rules.yml")
    return [r for r in _list((raw or {}).get("rules")) if isinstance(r, dict) and r.get("id")]


def semantic_chunks(semantic_dir: Path, root: Path) -> list[Chunk]:
    out: list[Chunk] = []
    rules = _rules(semantic_dir)
    rule_by_id = {str(r["id"]): r for r in rules}
    used_by: dict[str, list[dict[str, Any]]] = {}
    for r in rules:
        for m in _list(r.get("used_by")):
            used_by.setdefault(str(m), []).append(r)

    for f in sorted(semantic_dir.glob("*/metrics.yml")):
        raw = _read_yaml(f)
        if not isinstance(raw, dict):
            continue
        domain = _s(raw.get("domain")) or f.parent.name
        for mid, m in sorted((raw.get("metrics") or {}).items()):
            m = m or {}
            rules_used = "; ".join(f"{r['id']} {_s(r.get('name'))}: {_s(r.get('rule'))}" for r in used_by.get(str(mid), []))
            text = (f"Metric {mid} ({_s(m.get('label'))}), domain {domain}. {_s(m.get('description'))} "
                    f"Formula: {_s(m.get('formula'))}. Unit: {_s(m.get('unit'))}. Additivity: {_s(m.get('additivity'))}. "
                    f"Status: {_s(m.get('status'))}. Depends on: {_join(m.get('depends_on'))}."
                    + (f" Rules used: {rules_used}." if rules_used else ""))
            out.append(Chunk(f"metric:{domain}:{mid}", "metric", f"{_rel(f, root)}#{mid}",
                             f"{_s(m.get('label')) or mid} ({mid})", text))

    raw = _read_yaml(semantic_dir / "glossary.yml")
    for t in sorted((t for t in _list((raw or {}).get("terms")) if isinstance(t, dict) and t.get("id")),
                    key=lambda t: str(t["id"])):
        refs = "; ".join(f"{r} {_s(rule_by_id[r].get('name'))}" for r in map(str, _list(t.get("rule_refs")))
                         if r in rule_by_id)
        text = (f"Glossary term {_s(t.get('term'))}: {_s(t.get('definition'))} "
                + (f"Also called: {_join(t.get('synonyms'))}. " if t.get("synonyms") else "")
                + (f"Metrics using it: {_join(t.get('metrics_using'))}. " if t.get("metrics_using") else "")
                + (f"Rules: {refs}." if refs else ""))
        out.append(Chunk(f"term:{t['id']}", "term", f"semantic/glossary.yml#{t['id']}", _s(t.get("term")), text.strip()))

    for r in rules:
        text = (f"Business rule {r['id']} {_s(r.get('name'))}: {_s(r.get('rule'))} Why: {_s(r.get('why'))} "
                f"Value: {_value_text(r.get('value'))}. Used by metrics: {_join(r.get('used_by'))}. "
                f"Status: {_s(r.get('status'))}."
                + (" Confirmed: no, the value is assumed." if r.get("confirmed") is False else "")
                + (f" Assumptions: {_s(r.get('assumptions'))}" if r.get("assumptions") else ""))
        out.append(Chunk(f"rule:{r['id']}", "rule", f"semantic/business_rules.yml#{r['id']}",
                         f"{r['id']} {_s(r.get('name'))}", text.strip()))

    for f in sorted((semantic_dir / "question_trees").glob("*.yml")):
        t = _read_yaml(f)
        if not isinstance(t, dict) or not t.get("id"):
            continue
        branches = "; ".join(f"by {_s(b.get('by'))}: {_s(b.get('question'))}" for b in _list(t.get("branches"))
                             if isinstance(b, dict))
        text = (f"Question tree {t['id']}: {_s(t.get('question'))} Root metric: {_s(t.get('root_metric'))}. "
                + (f"Decomposition: {_join(t.get('decompose'))}. " if t.get("decompose") else "")
                + (f"Branches: {branches}. " if branches else "")
                + (f"Stop when: {_s(t.get('stop_when'))}." if t.get("stop_when") else ""))
        out.append(Chunk(f"tree:{t['id']}", "tree", _rel(f, root), str(t["id"]), text.strip()))
    return out


# ------------------------------------------------------------------------------------------ markdown
_FRONT_MATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_QROW = re.compile(r"^\|\s*(Q\d+)\s*\|(.*)\|\s*$")


def split_markdown(text: str) -> list[tuple[str, str, str]]:
    """(heading path, anchor, body) per section; code fences are not scanned for headings."""
    text = _FRONT_MATTER.sub("", text, count=1)
    stack: list[tuple[int, str]] = []
    sections: list[tuple[str, str, list[str]]] = []
    cur: list[str] = []
    path, anchor = "", ""
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else _HEADING.match(line)
        if m:
            sections.append((path, anchor, cur))
            level, title = len(m.group(1)), m.group(2)
            stack = [s for s in stack if s[0] < level] + [(level, title)]
            path, anchor, cur = " > ".join(t for _, t in stack), slugify(title), []
        else:
            cur.append(line)
    sections.append((path, anchor, cur))
    return [(p, a, "\n".join(lines).strip()) for p, a, lines in sections if "\n".join(lines).strip()]


def pack(body: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split a section body into pieces of at most ~`limit` characters, on blank lines, then on lines."""
    if len(body) <= limit:
        return [body]
    units: list[str] = []
    for para in re.split(r"\n\s*\n", body):
        if len(para) <= limit:
            units.append(para)
        else:
            units.extend(para.splitlines())
    pieces: list[str] = []
    cur = ""
    for u in units:
        if cur and len(cur) + len(u) + 2 > limit:
            pieces.append(cur)
            cur = u
        else:
            cur = f"{cur}\n\n{u}" if cur else u
    if cur:
        pieces.append(cur)
    return [p[: limit * 2] for p in pieces if p.strip()]


def markdown_chunks(path: Path, root: Path, kind: str) -> list[Chunk]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    rel = _rel(path, root)
    is_problem = path.name == "problem-statement.md"
    doc_title = path.stem
    first = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if first:
        doc_title = first.group(1).strip()
    out: list[Chunk] = []
    for heading, anchor, body in split_markdown(text):
        if is_problem:
            lines = body.splitlines()
            qrows = [_QROW.match(ln) for ln in lines]
            for ln, m in zip(lines, qrows, strict=True):
                if not m:
                    continue
                cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                qid = cells[0]
                text_q = (f"Question {qid} ({heading}): {cells[1] if len(cells) > 1 else ''} "
                          f"Metric or tool: {cells[2] if len(cells) > 2 else ''}. "
                          f"Domain: {cells[3] if len(cells) > 3 else ''}. "
                          f"Answerable: {cells[4] if len(cells) > 4 else ''}.")
                out.append(Chunk(f"question:{qid}", "question", f"{rel}#{qid}", f"{qid} {cells[1][:80] if len(cells) > 1 else ''}", text_q))
            if any(qrows):
                rest = [ln for ln, m in zip(lines, qrows, strict=True) if not m]
                body = "\n".join(rest).strip()
                if len([ln for ln in rest if ln.strip()]) <= 2:
                    continue
        if not body.strip():
            continue
        for i, piece in enumerate(pack(body)):
            suffix = f"-p{i + 1}" if i else ""
            out.append(Chunk(f"{kind}:{rel}#{anchor}{suffix}", kind, f"{rel}#{anchor}{suffix}" if anchor else rel,
                             f"{doc_title} > {heading}" if heading else doc_title,
                             f"{doc_title} > {heading}\n{piece}" if heading else f"{doc_title}\n{piece}"))
    return out


def doc_chunks(root: Path) -> list[Chunk]:
    files: list[tuple[Path, str]] = []
    for rel, kind in DOC_FILES:
        files.append((root / rel, kind))
    for pattern, kind in DOC_GLOBS:
        files.extend((p, kind) for p in sorted(root.glob(pattern)))
    out: list[Chunk] = []
    for path, kind in files:
        if path.is_file():
            out.extend(markdown_chunks(path, root, kind))
    return out


# ------------------------------------------------------------------------------------------ dbt data definitions
def manifest_chunks(manifest_path: Path, root: Path) -> list[Chunk]:
    try:
        raw = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rel = _rel(Path(manifest_path), root)
    nodes = [n for n in (raw.get("nodes") or {}).values() if n.get("resource_type") in ("model", "seed")]
    out: list[Chunk] = []
    for n in sorted(nodes, key=lambda n: (n.get("schema", ""), n.get("name", ""))):
        table = f"{n.get('schema')}.{n.get('name')}"
        if _s(n.get("description")):
            out.append(Chunk(f"column:{table}", "column", f"{rel}#{table}", table,
                             f"Table {table}: {_s(n.get('description'))}"))
        for cname, c in sorted((n.get("columns") or {}).items()):
            c = c or {}
            meta = c.get("meta") or {}
            if not _s(c.get("description")):
                continue
            text = (f"Column {table}.{cname}"
                    + (f" ({_s(meta.get('business_name'))})" if meta.get("business_name") else "")
                    + f": {_s(c.get('description'))}"
                    + (f" Type: {_s(c.get('data_type'))}." if c.get("data_type") else "")
                    + (f" Unit: {_s(meta.get('unit'))}." if meta.get("unit") else "")
                    + (f" Allowed values: {_join(meta.get('allowed_values'))}." if meta.get("allowed_values") else "")
                    + (f" Caveat: {_s(meta.get('caveat'))}." if meta.get("caveat") else ""))
            out.append(Chunk(f"column:{table}.{cname}", "column", f"{rel}#{table}.{cname}", f"{table}.{cname}", text))
    return out


def load_business_chunks(root: Path, semantic_dir: Path | None = None, manifest_path: Path | None = None) -> list[Chunk]:
    root = Path(root)
    sem = Path(semantic_dir) if semantic_dir else root / "semantic"
    man = Path(manifest_path) if manifest_path else root / "warehouse" / "dbt" / "target" / "manifest.json"
    chunks = semantic_chunks(sem, root) + doc_chunks(root) + manifest_chunks(man, root)
    seen: dict[str, int] = {}
    unique: list[Chunk] = []
    for c in chunks:                                  # ids must be unique: suffix a repeated one
        n = seen.get(c.id, 0)
        seen[c.id] = n + 1
        unique.append(c if n == 0 else Chunk(f"{c.id}~{n + 1}", c.kind, c.source, c.title, c.text))
    return sorted(unique, key=lambda c: c.id)


def business_corpus_hash(chunks: list[Chunk]) -> str:
    return corpus_hash([(c.id, f"{c.kind}|{c.source}|{c.text}") for c in chunks])


_SIG_CACHE: dict[str, tuple[Any, str]] = {}


def current_business_hash(root: Path, semantic_dir: Path | None = None, manifest_path: Path | None = None) -> str:
    """Hash of the corpus as it is now on disk (cached per file-stat signature: cheap to call per tool call)."""
    root = Path(root)
    sem = Path(semantic_dir) if semantic_dir else root / "semantic"
    man = Path(manifest_path) if manifest_path else root / "warehouse" / "dbt" / "target" / "manifest.json"
    paths = [*sem.rglob("*.yml"), man, root / "docs" / "problem-statement.md", root / "docs" / "data-discovery.md",
             *sorted((root / "docs" / "domains").glob("*.md")), *sorted((root / "docs" / "playbooks").glob("*.md"))]
    sig = tuple((p.as_posix(), p.stat().st_mtime_ns, p.stat().st_size) for p in paths if p.is_file())
    key = str(root)
    cached = _SIG_CACHE.get(key)
    if cached and cached[0] == sig:
        return cached[1]
    h = business_corpus_hash(load_business_chunks(root, sem, man))
    _SIG_CACHE[key] = (sig, h)
    return h


# ------------------------------------------------------------------------------------------ products
def product_text(row: dict[str, Any]) -> str:
    """One searchable string per article: attributes then the description (nullable)."""
    def g(k: str) -> str:
        return _s(row.get(k))

    colour = g("colour_group_name")
    perceived = " ".join(x for x in (g("perceived_colour_value_name"), g("perceived_colour_master_name")) if x)
    parts = [f"{g('prod_name')} - {g('product_type_name')}.",
             (f"Product group: {g('product_group_name')}. Index group: {g('index_group_name')}. "
              f"Garment group: {g('garment_group_name')}. Department: {g('department_name')}."),
             f"Colour: {colour}" + (f" (perceived {perceived})" if perceived else "") + "."]
    if g("detail_desc"):
        parts.append(g("detail_desc"))
    return " ".join(parts)


def load_product_docs(db_path: Path) -> list[dict[str, Any]]:
    """Read-only. article_id stays text. Returns one dict per article with the attributes and `text`."""
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cur = con.execute(PRODUCT_SQL)
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
    finally:
        con.close()
    docs = []
    for r in rows:
        docs.append({
            "article_id": str(r["article_id"]), "prod_name": _s(r["prod_name"]),
            "product_type": _s(r["product_type_name"]), "product_group": _s(r["product_group_name"]),
            "index_group": _s(r["index_group_name"]), "garment_group": _s(r["garment_group_name"]),
            "department": _s(r["department_name"]), "colour_group": _s(r["colour_group_name"]),
            "perceived_colour": " ".join(x for x in (_s(r["perceived_colour_value_name"]),
                                                     _s(r["perceived_colour_master_name"])) if x),
            "text": product_text(r)})
    return docs


_FP_CACHE: dict[str, tuple[Any, str]] = {}


def product_fingerprint(db_path: Path) -> str | None:
    """`count:xor-of-row-hashes` computed inside DuckDB (cheap, order independent); None when unreadable."""
    import duckdb

    p = Path(db_path)
    if not p.is_file():
        return None
    sig = (p.stat().st_mtime_ns, p.stat().st_size)
    cached = _FP_CACHE.get(str(p))
    if cached and cached[0] == sig:
        return cached[1]
    try:
        con = duckdb.connect(str(p), read_only=True)
        try:
            n, x = con.execute(PRODUCT_FINGERPRINT_SQL).fetchone()
        finally:
            con.close()
    except duckdb.Error:
        return None
    fp = f"{n}:{x}"
    _FP_CACHE[str(p)] = (sig, fp)
    return fp
