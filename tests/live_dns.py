"""Integration test restricted to two throwaway CI containers. No home network data."""

import asyncio
import os
import tempfile
import time
from urllib.parse import urlsplit

from frostscope import pihole, probe, scope
from frostscope.app import create

assert os.environ.get("GITHUB_ACTIONS") == "true"
servers = [
    dict(address="http://172.29.94.11", auth="password", password="disposable-fixture-password"),
    dict(address="http://172.29.94.12", auth="none"),
]


def wait_for(node):
    for _ in range(45):
        data, error = pihole.fetch(node)
        if data is not None:
            return data
        time.sleep(2)
    raise AssertionError(error)


for i, s in enumerate(servers):
    initial = wait_for(s)
    ip = urlsplit(s["address"]).hostname
    hit = asyncio.run(probe.check(ip, 80, scope.DEFAULTS))
    assert hit and 100 <= hit["code"] <= 599 and hit["url"] == s["address"] + "/"
    print("Pi-hole web service verified", ip, hit["code"])
    assert not initial["hosts"] and not initial["cnameRecords"]
    with pihole.API(s) as api:
        api.add(
            initial,
            {
                "hosts": [f"192.0.2.{i + 1} host{i}.test", f"192.0.2.{i + 3} conflict.test"],
                "cnameRecords": [f"alias{i}.test,host{i}.test"],
            },
        )
    time.sleep(2)
    assert len(wait_for(s)["hosts"]) == 2

with tempfile.TemporaryDirectory() as d:
    app = create(d, "temporary-dashboard-passphrase")
    web = app.test_client()
    web.environ_base["HTTP_X_FROSTSCOPE"] = "1"
    assert web.post("/api/login", json={"password": "temporary-dashboard-passphrase"}).status_code == 200
    assert web.post("/api/settings", json=dict(pihole=True, scheduled=False)).status_code == 200
    for server in servers:
        rev = web.get("/api/pihole").json["revision"]
        for action in ("test", "save"):
            reply = web.post("/api/pihole/servers", json=dict(action=action, revision=rev, **server))
            assert reply.status_code == 200, reply.data
            if action == "test":
                assert reply.json["count"] == 3
    plug = app.extensions["plugin"]
    view = web.get("/api/pihole").json
    assert [n["auth"] for n in view["nodes"]] == ["password", "none"]
    assert all("password" not in n for n in view["nodes"])
    assert (
        web.post("/api/pihole", json=dict(action="sync", revision=view["revision"])).status_code == 200
    )
    assert plug.lock.acquire(timeout=120)
    plug.lock.release()
    report = web.get("/api/pihole").json
    print(report)
    assert len(report["conflicts"]) == 1 and report["conflicts"][0]["name"] == "conflict.test"
    assert len(report["backups"]) == 4
    assert all(x.get("added") == 2 for x in report["results"].values())
    for i, s in enumerate(servers):
        records = wait_for(s)
        assert sorted(records["hosts"]) == sorted(
            ["192.0.2.1 host0.test", "192.0.2.2 host1.test", f"192.0.2.{i + 3} conflict.test"]
        )
        assert len(records["cnameRecords"]) == 2
print("Two-way Pi-hole sync, conflict preservation, CNAME and backups verified.")
