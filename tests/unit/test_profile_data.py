"""Unit tests for scripts/profile_data.py, run on the committed synthetic sample."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import profile_data

SAMPLE = Path(__file__).resolve().parents[2] / "warehouse" / "data" / "sample"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("doc") / "doc.md"
    assert profile_data.main(["--source", "sample", "--dir", str(SAMPLE), "--out", str(out)]) == 0
    return out


def test_headings_and_verdict(run):
    text = run.read_text(encoding="utf-8")
    for h in ("## Profile: sample (synthetic)", "### Row counts and date range", "### Weekly lines",
              "### BR05 channel mapping verdict", "### Price distribution (price index)", "### Keys and ids"):
        assert h in text
    assert "`1=Store, 2=Online` is SUPPORTED" in text
    assert "channel 1 behaves like Store (drops >= 30%)" in text
    assert "channel 2 behaves like Online (rises or drops < 30%)" in text
    assert "matches assumption: yes" in text


def test_no_ids_leak(run):
    text = run.read_text(encoding="utf-8")
    assert not re.search(r"\b[0-9a-f]{64}\b", text)
    assert not re.search(r"(?<!\d)\d{10}(?!\d)", text)


def test_regenerate_replaces_section(run):
    profile_data.main(["--source", "sample", "--dir", str(SAMPLE), "--out", str(run)])
    text = run.read_text(encoding="utf-8")
    assert text.count("<!-- profile:sample:start -->") == 1
    assert text.count("## Profile: sample (synthetic)") == 1


def test_other_content_preserved(tmp_path):
    out = tmp_path / "d.md"
    out.write_text("# Intro\n\n<!-- profile:raw:start -->\npending\n<!-- profile:raw:end -->\n", encoding="utf-8")
    profile_data.main(["--source", "sample", "--dir", str(SAMPLE), "--out", str(out)])
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Intro") and "pending" in text and "<!-- profile:sample:end -->" in text


def test_missing_dir_fails(tmp_path):
    assert profile_data.main(["--source", "raw", "--dir", str(tmp_path / "nope"), "--out", str(tmp_path / "x.md")]) == 1
