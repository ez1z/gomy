import importlib.util
from pathlib import Path

import store

SPEC = importlib.util.spec_from_file_location(
    "seed_demo", Path(__file__).resolve().parent.parent / "tools" / "seed_demo.py")
seed_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed_demo)


def test_seed_demo_is_idempotent():
    first = seed_demo.seed()
    assert first["type"] == "no_shelter" and first["note"] == seed_demo.NOTE
    assert first["photo_url"] is None and first["status"] == "active"
    assert seed_demo.seed() is None
    assert len(store.list_reports(101.0, 3.0, 102.0, 3.5)) == 1
