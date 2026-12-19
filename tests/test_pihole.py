import tempfile
import unittest
from unittest.mock import patch

from frostscope import pihole, store


class SyncTests(unittest.TestCase):
    def test_merge_and_conflicts(self):
        live = {
            "a": {
                "hosts": [
                    "192.0.2.1 PC.test printer.test",
                    "192.0.2.2 duplicate.test",
                    "192.0.2.8 both.test",
                ],
                "cnameRecords": ["alias.test,pc.test,60", "mix.test,pc.test"],
            },
            "b": {
                "hosts": [
                    "192.0.2.1 pc.TEST.",
                    "192.0.2.3 duplicate.test",
                    "192.0.2.5 mix.test",
                    "2001:db8::1 both.test",
                ],
                "cnameRecords": ["files.test,printer.test"],
            },
        }
        delta, conflicts = pihole.merge(live)
        self.assertEqual([v["name"] for v in conflicts], ["duplicate.test", "mix.test"])
        self.assertEqual(
            delta["a"], dict(hosts=["2001:db8::1 both.test"], cnameRecords=["files.test,printer.test"])
        )
        self.assertEqual(
            delta["b"],
            dict(
                hosts=["192.0.2.8 both.test", "192.0.2.1 printer.test"],
                cnameRecords=["alias.test,pc.test,60"],
            ),
        )
        for n in live:
            for field in pihole.KEYS:
                live[n][field].extend(delta[n][field])
        self.assertFalse(any(any(d.values()) for d in pihole.merge(live)[0].values()))

    def test_abort_if_drifted(self):
        with patch.dict("os.environ", {}, clear=True):
            api = pihole.API({"address": "http://192.168.50.1", "slot": 1})
        with (
            patch.object(api, "read", return_value={"hosts": ["192.0.2.1 changed"], "cnameRecords": []}),
            patch.object(api, "call") as write,
        ):
            with self.assertRaises(pihole.Issue):
                api.add(
                    {"hosts": [], "cnameRecords": []}, {"hosts": ["192.0.2.2 new"], "cnameRecords": []}
                )
            write.assert_not_called()

    def test_offline_server_not_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = store.Store(tmp)
            server = [dict(node=str(i), slot=i, address=f"http://192.168.50.{i}") for i in range(1, 5)]
            with repo.open() as db:
                pihole.save(
                    db, server[3], dict(hosts=["192.0.2.24 stale"], cnameRecords=[]), "Previously online"
                )

            def fake(n):
                if n["slot"] == 4:
                    return None, "Offline"
                return dict(hosts=["192.0.2.1 service.test"], cnameRecords=[]), ""

            plugin = pihole.Plugin(repo)
            with (
                patch.object(pihole, "nodes", return_value=server),
                patch.object(pihole, "fetch", side_effect=fake),
                patch.object(pihole, "API") as client,
            ):
                plugin.start({"action": "refresh", "revision": "stack"})
                self.assertTrue(plugin.lock.acquire(timeout=5))
                plugin.lock.release()
                client.assert_not_called()
                with repo.open() as db:
                    info = plugin.view(db)
                    self.assertEqual(len(info["backups"]), 4)
                    self.assertEqual(info["results"][server[3]["address"]]["error"], "Offline")
                    self.assertTrue(info["nodes"][3]["last"]["id"])
