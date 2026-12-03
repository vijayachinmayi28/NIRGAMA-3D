"""Frontend/backend communication tests: REST and the live WebSocket.

These need fastapi + httpx (installed by start.bat). They are skipped, not faked, when missing.
"""
import unittest

try:
    from fastapi.testclient import TestClient
    from server.app import app
    HAVE = True
except Exception:       # pragma: no cover
    HAVE = False


@unittest.skipUnless(HAVE, "fastapi/httpx not installed - API tests skipped")
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health_and_listing(self):
        h = self.client.get("/api/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertEqual(h["problems"], [])
        b = self.client.get("/api/buildings").json()
        self.assertEqual(b[0]["id"], "two_floor_teaching_block")
        self.assertEqual(self.client.get("/api/buildings/nope").status_code, 404)
        self.assertEqual(self.client.get("/api/buildings/two_floor_teaching_block").json()["schema_version"][:3], "0.1")
        self.assertGreaterEqual(len(self.client.get("/api/samples").json()), 1)

    def test_compare_runs_real_simulations(self):
        body = {"building_id": "two_floor_teaching_block",
                "scenarios": [{"name": "A", "occupants": 60, "strategy": "nearest"},
                              {"name": "B", "occupants": 60, "strategy": "optimised"}]}
        r = self.client.post("/api/compare", json=body)
        self.assertEqual(r.status_code, 200)
        res = r.json()["results"]
        self.assertEqual([x["total"] for x in res], [60, 60])
        bad = self.client.post("/api/compare", json={"building_id": "two_floor_teaching_block",
                                                     "scenarios": [{"strategy": "nope"}]})
        self.assertEqual(bad.status_code, 400)

    def test_export(self):
        res = self.client.post("/api/compare", json={"building_id": "two_floor_teaching_block",
                                                     "scenarios": [{"name": "A", "occupants": 30}]}).json()
        csv_text = self.client.post("/api/export?format=csv", json=res).text
        self.assertIn("evacuation_time_s", csv_text.splitlines()[0])
        self.assertEqual(self.client.post("/api/export?format=json", json=res).json()["results"][0]["total"], 30)
        self.assertEqual(self.client.post("/api/export?format=xml", json=res).status_code, 400)

    def test_websocket_live_session(self):
        with self.client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "configure", "building_id": "two_floor_teaching_block",
                          "scenario": {"occupants": 40}})
            init = ws.receive_json()
            self.assertEqual(init["type"], "init")
            self.assertEqual(len(init["frame"]["agents"]), 40)
            ws.send_json({"type": "speed", "value": 10})
            self.assertEqual(ws.receive_json()["type"], "ack")
            ws.send_json({"type": "start"})
            t_seen = 0.0
            for _ in range(40):
                m = ws.receive_json()
                if m["type"] == "frame":
                    t_seen = max(t_seen, m["t"])
                if t_seen > 5.0:
                    break
            self.assertGreater(t_seen, 5.0)
            ws.send_json({"type": "ignite", "floor": "F0", "x": 10, "y": 4})
            ws.send_json({"type": "agent_analyze", "horizon": 30})
            got_agent = False
            for _ in range(200):
                m = ws.receive_json()
                if m["type"] == "agent_result":
                    got_agent = True
                    break
            self.assertTrue(got_agent)

    def test_websocket_reports_bad_messages(self):
        with self.client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "start"})
            self.assertEqual(ws.receive_json()["type"], "error")


if __name__ == "__main__":
    unittest.main()
