"""检查 Web 生命周期、接口和 WebSocket 快照。"""
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from elevator_scheduler.scheduler import Scheduler
from elevator_scheduler.web.app import create_app


def run_smoke_test() -> None:
    Scheduler.reset()
    with patch("elevator_scheduler.audio._raw_beep"), TestClient(create_app()) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/js/main.js").status_code == 200
        assert client.get("/docs").status_code == 200
        state = client.get("/api/v1/state")
        assert state.status_code == 200 and len(state.json()["elevators"]) == 4
        request = client.post("/api/v1/hall-request", json={"floor": 2, "direction": "UP"})
        assert request.status_code == 200 and request.json()["accepted"]
        assert client.post("/api/v1/elevators/1/maintenance/toggle").json()["maintenance"]
        rejected = client.post("/api/v1/car-request", json={"elevator_no": 1, "floor": 5})
        assert rejected.status_code == 200 and not rejected.json()["accepted"]
        assert not client.post("/api/v1/elevators/1/maintenance/toggle").json()["maintenance"]
        assert client.post("/api/v1/emergency/toggle").json()["emergency"]
        assert not client.post("/api/v1/emergency/toggle").json()["emergency"]
        with client.websocket_connect("/ws") as websocket:
            snapshot = websocket.receive_json()
            assert snapshot["type"] == "state_snapshot"
            assert len(snapshot["elevators"]) == 4
        assert client.get("/api/v1/stats").status_code == 200
        assert client.get("/api/v1/history").status_code == 200
    Scheduler.reset()
    print("PASS: homepage, static files, API, hall request, maintenance rejection, emergency toggle, WebSocket snapshot, shutdown")


if __name__ == "__main__":
    run_smoke_test()
