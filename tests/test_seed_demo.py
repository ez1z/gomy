import importlib.util
from pathlib import Path

import store

SPEC = importlib.util.spec_from_file_location(
    "seed_demo", Path(__file__).resolve().parent.parent / "tools" / "seed_demo.py")
seed_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed_demo)


def test_seed_demo_is_idempotent():
    first = seed_demo.seed()
    no_shelter = first["no_shelter"]
    narrow_path = first["narrow_path"]
    assert no_shelter["type"] == "no_shelter" and no_shelter["note"] == seed_demo.NOTE
    assert narrow_path["type"] == "narrow_path"
    assert narrow_path["note"] == seed_demo.ACCESSIBILITY_NOTE
    assert no_shelter["photo_url"] is None and no_shelter["status"] == "active"
    assert narrow_path["photo_url"] is None and narrow_path["status"] == "active"

    second = seed_demo.seed()
    assert second == {"no_shelter": None, "narrow_path": None}
    reports = store.list_reports(101.0, 3.0, 102.0, 3.5)
    assert len(reports) == 2
    assert {report["note"] for report in reports} == {
        seed_demo.NOTE, seed_demo.ACCESSIBILITY_NOTE,
    }


def test_seed_demo_creates_missing_report_when_other_exists():
    store.create_report("no_shelter", seed_demo.LAT, seed_demo.LON, seed_demo.NOTE,
                        "existing", "test")
    result = seed_demo.seed()
    assert result["no_shelter"] is None
    assert result["narrow_path"]["type"] == "narrow_path"
    assert result["narrow_path"]["note"] == seed_demo.ACCESSIBILITY_NOTE
    assert len(store.list_reports(101.0, 3.0, 102.0, 3.5)) == 2
