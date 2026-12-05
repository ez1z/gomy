def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["weather"]) == {"last", "error"}


def test_web_page_is_revalidated(client):
    r = client.get("/")
    if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
        assert r.headers["cache-control"] == "no-cache"
