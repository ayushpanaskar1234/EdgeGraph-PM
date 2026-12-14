"""One isolated, real-simulator integration run for TASK-011; no hardware access."""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app.core.config import settings
from app.main import app


def observe(client: TestClient) -> dict:
    anomaly = client.get("/api/machines/M01/anomaly/latest").json()
    features = client.get("/api/machines/M01/features/latest").json()
    fft = client.get("/api/machines/M01/fft/latest").json()
    system = client.get("/api/system/status").json()
    graph = client.get("/api/graph/impact").json()
    alerts = client.get("/api/alerts").json()["events"]
    return {"scenario": system["scenario"], "source": system["active_data_source"],
            "anomaly_state": anomaly["state"], "classification": anomaly["machine_condition"],
            "score": anomaly["result"]["decision_function_score"] if anomaly["result"] else None,
            "feature_state": features["state"], "fft_state": fft["state"],
            "sampling_hz": features["window"]["quality"]["effective_rate_hz"] if features["window"] else None,
            "temperature_advisory": system["temperature_advisory"]["state"],
            "temperature_c": system["temperature_advisory"]["latest_temperature_c"],
            "graph_impact": graph["availability"], "affected": graph["affected"],
            "events": [{"event_id": e["event_id"], "status": e["status"]} for e in alerts]}


def wait_for(client: TestClient, predicate, seconds: int) -> tuple[bool, dict]:
    deadline = time.monotonic() + seconds
    last = observe(client)
    while time.monotonic() < deadline:
        if predicate(last):
            return True, last
        time.sleep(1)
        last = observe(client)
    return predicate(last), last


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.database.exists():
        raise FileExistsError("Use a new isolated database path")
    settings.database_path = args.database
    settings.simulation_seed = 42
    settings.simulation_temperature_ramp_c_per_second = 5.0
    with TestClient(app) as client:
        graph = client.get("/api/graph").json()
        bfs = client.get("/api/graph/traversal", params={"start_machine_id": "M01", "algorithm": "BFS"}).json()["ordered"]
        dfs = client.get("/api/graph/traversal", params={"start_machine_id": "M01", "algorithm": "DFS"}).json()["ordered"]
        started = client.post("/api/simulation/start", json={"scenario": "NORMAL"}).json()
        session_id = started["session_id"]
        try:
            normal_ok, normal = wait_for(client, lambda s: s["classification"] == "NORMAL" and s["fft_state"] == "READY", 12)
            client.post("/api/simulation/scenario", json={"scenario": "ABNORMAL_VIBRATION"})
            abnormal_ok, abnormal = wait_for(client, lambda s: s["graph_impact"] == "ACTIVE", 18)
            client.post("/api/simulation/scenario", json={"scenario": "NORMAL"})
            resolved_ok, resolved = wait_for(client, lambda s: any(e["status"] == "RESOLVED" for e in s["events"]) and s["graph_impact"] == "NO_ACTIVE_IMPACT", 18)
            client.post("/api/simulation/scenario", json={"scenario": "ELEVATED_TEMPERATURE"})
            elevated_ok, elevated = wait_for(client, lambda s: s["temperature_advisory"] == "WARNING", 12)
            vibration = client.get("/api/machines/M01/history", params={"type": "vibration", "limit": 100}).json()
            temperature = client.get("/api/machines/M01/history", params={"type": "temperature", "limit": 100}).json()
        finally:
            client.post("/api/simulation/stop")
        stopped = observe(client)
        db_status = client.get("/api/database/status").json()
    with TestClient(app) as client:
        history = client.get(f"/api/history/sessions/{session_id}").json()
        saved_events = client.get("/api/history/alerts", params={"session_id": session_id}).json()
        after_restart = client.get("/api/system/status").json()
    with sqlite3.connect(args.database) as db:
        impact_snapshots = db.execute("SELECT impact_state, count(*) FROM impact_snapshots WHERE session_id=? GROUP BY impact_state", (session_id,)).fetchall()
    report = {"session_id": session_id, "normal_ready": normal_ok, "normal": normal,
              "abnormal_confirmed": abnormal_ok, "abnormal": abnormal,
              "resolved": resolved_ok, "resolution": resolved,
              "elevated_warning": elevated_ok, "elevated": elevated,
              "vibration_chart_records": len(vibration["records"]),
              "temperature_chart_records": len(temperature["records"]),
              "graph_nodes": [{"id": n["machine_id"], "type": n["machine_type"]} for n in graph["nodes"]],
              "graph_edges": len(graph["edges"]), "bfs": bfs, "dfs": dfs,
              "stopped": stopped, "database_status": db_status, "saved_session": history,
              "saved_event_total": saved_events["total"],
              "impact_snapshots": impact_snapshots,
              "after_restart": {"acquisition_status": after_restart["acquisition_status"],
                                "machine_condition": after_restart["machine_condition"]}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("session_id", "normal_ready", "abnormal_confirmed", "resolved", "elevated_warning", "vibration_chart_records", "temperature_chart_records", "graph_nodes", "graph_edges", "bfs", "dfs", "saved_session", "saved_event_total", "impact_snapshots", "after_restart")}, default=str))


if __name__ == "__main__":
    main()
