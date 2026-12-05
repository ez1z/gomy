import uuid
from types import SimpleNamespace

import app as gomy_app


def _req(xff=None, peer="9.9.9.9"):
    headers = {"x-forwarded-for": xff} if xff is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_hops_zero_ignores_xff(monkeypatch):
    monkeypatch.delenv("GOMY_PROXY_HOPS", raising=False)
    assert gomy_app.client_ip(_req("evil, 1.2.3.4")) == "9.9.9.9"


def test_hops_one_takes_rightmost(monkeypatch):
    monkeypatch.setenv("GOMY_PROXY_HOPS", "1")
    assert gomy_app.client_ip(_req("evil, 1.2.3.4")) == "1.2.3.4"


def test_hops_two_takes_second_from_right(monkeypatch):
    monkeypatch.setenv("GOMY_PROXY_HOPS", "2")
    assert gomy_app.client_ip(_req("a, b, c")) == "b"


def test_missing_header_or_too_few_entries_falls_back(monkeypatch):
    monkeypatch.setenv("GOMY_PROXY_HOPS", "1")
    assert gomy_app.client_ip(_req()) == "9.9.9.9"
    monkeypatch.setenv("GOMY_PROXY_HOPS", "3")
    assert gomy_app.client_ip(_req("a, b")) == "9.9.9.9"


def test_invalid_env_is_zero(monkeypatch):
    for v in ("abc", "", "-2"):
        monkeypatch.setenv("GOMY_PROXY_HOPS", v)
        assert gomy_app.client_ip(_req("evil, 1.2.3.4")) == "9.9.9.9"


def test_spoofed_leftmost_xff_does_not_reset_report_limit(client, monkeypatch):
    monkeypatch.setenv("GOMY_PROXY_HOPS", "1")
    codes = []
    for i in range(21):
        r = client.post(
            "/api/reports",
            data={"type": "blocked", "lat": "3.13", "lon": "101.69", "device_id": str(uuid.uuid4())},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 1.2.3.4"},
        )
        codes.append(r.status_code)
    assert codes[:20] == [201] * 20 and codes[20] == 429
