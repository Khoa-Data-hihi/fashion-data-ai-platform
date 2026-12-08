"""Pre-check every report under docs/reports/ against the read-only sample warehouse (tolerates an empty folder)."""
import pytest
from fdp_mcp import reports as R

pytestmark = pytest.mark.integration


def test_check_all_reports_on_sample(capsys):
    files = R.report_files()
    if not files:
        pytest.skip("docs/reports/ holds no reports yet")
    failed = []
    with capsys.disabled():
        print()
        for f in files:
            res = R.precheck(f, rerun=True)
            print(res.format())
            if not res.ok:
                failed.append(f.name)
    assert not failed, f"pre-check failed for: {failed}"


def test_list_reports_summaries():
    rows = R.list_reports()
    for row in rows:
        assert set(row) >= {"file", "title", "skill", "status", "created", "precheck"}
        assert row["status"] in R.STATUSES, row
