"""Read-only stationary COM3 acquisition through the existing hardware API.

Run only after the user releases COM3. This never sends commands to the board.
"""

import argparse
import json
import sqlite3
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


def snapshot(client: TestClient) -> dict:
    paths = {
        "hardware": "/api/hardware/status", "processing": "/api/processing/status",
        "features": "/api/machines/M01/features/latest", "fft": "/api/machines/M01/fft/latest",
        "latest": "/api/machines/M01/latest", "anomaly": "/api/machines/M01/anomaly/latest",
        "database": "/api/database/status",
    }
    return {name: client.get(path).json() for name, path in paths.items()}


def summarize_db(path: Path, session_id: str) -> dict:
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        session = db.execute("SELECT source, status FROM monitoring_sessions WHERE session_id=?", (session_id,)).fetchone()
        counts = {kind: db.execute("SELECT count(*) FROM sensor_readings WHERE session_id=? AND record_type=?", (session_id, kind)).fetchone()[0]
                  for kind in ("vibration", "temperature")}
        times = [row[0] for row in db.execute("SELECT source_timestamp_ms FROM sensor_readings WHERE session_id=? AND record_type='vibration' ORDER BY source_timestamp_ms", (session_id,))]
        deltas = [b - a for a, b in zip(times, times[1:])]
        feature_states = {row[0]: row[1] for row in db.execute("SELECT status, count(*) FROM feature_windows WHERE session_id=? GROUP BY status", (session_id,))}
        first_temp = db.execute("SELECT temp_c FROM sensor_readings WHERE session_id=? AND record_type='temperature' ORDER BY source_timestamp_ms LIMIT 1", (session_id,)).fetchone()
        last_temp = db.execute("SELECT temp_c FROM sensor_readings WHERE session_id=? AND record_type='temperature' ORDER BY source_timestamp_ms DESC LIMIT 1", (session_id,)).fetchone()
        return {"session_id": session_id, "source": session["source"] if session else None,
                "status": session["status"] if session else None, "records": counts,
                "vibration_elapsed_source_s": (times[-1] - times[0]) / 1000 if len(times) > 1 else None,
                "vibration_effective_hz": (len(times) - 1) * 1000 / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else None,
                "interval_ms": {"min": min(deltas), "median": statistics.median(deltas), "max": max(deltas),
                                "mean": statistics.mean(deltas), "p95": sorted(deltas)[int(.95 * (len(deltas)-1))],
                                "over_60_ms": sum(delta > 60 for delta in deltas)} if deltas else None,
                "feature_states": feature_states,
                "first_temperature_c": first_temp[0] if first_temp else None,
                "last_temperature_c": last_temp[0] if last_temp else None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=300)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings.database_path = args.database
    samples = []
    start = time.monotonic()
    with TestClient(app) as client:
        ports = client.get("/api/hardware/ports").json()["ports"]
        if not any(port["port"] == "COM3" for port in ports):
            raise RuntimeError("COM3 is not available")
        response = client.post("/api/hardware/connect", json={"port": "COM3", "baud_rate": 115200})
        if response.status_code != 200:
            raise RuntimeError(f"Connect failed: HTTP {response.status_code}: {response.text}")
        session_id = response.json()["session_id"]
        try:
            while time.monotonic() - start < args.seconds:
                time.sleep(min(5, max(0, args.seconds - (time.monotonic() - start))))
                samples.append(snapshot(client))
                if samples[-1]["hardware"]["connection_state"] == "ERROR":
                    break
        finally:
            before_disconnect = snapshot(client)
            client.post("/api/hardware/disconnect")
    duration = time.monotonic() - start
    with TestClient(app) as client:
        history = client.get(f"/api/history/sessions/{session_id}").json()
    result = {"requested_seconds": args.seconds, "actual_seconds": duration,
              "poll_count": len(samples), "first": samples[0] if samples else None,
              "last": before_disconnect, "fft_ready_polls": sum(s["fft"]["state"] == "READY" for s in samples),
              "fft_nonready_polls": sum(s["fft"]["state"] != "READY" for s in samples),
              "history_after_restart": history, "database": summarize_db(args.database, session_id)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"actual_seconds": duration, "session_id": session_id,
                      "hardware": before_disconnect["hardware"], "database": result["database"],
                      "fft_ready_polls": result["fft_ready_polls"], "fft_nonready_polls": result["fft_nonready_polls"]}))


if __name__ == "__main__":
    main()
