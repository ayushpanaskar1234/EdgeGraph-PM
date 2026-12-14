"""Capture bounded diagnostic snippets from one COM3 startup; never writes to device."""

import json
import time

import serial


def main() -> None:
    counts = {"valid_json": 0, "invalid_utf8": 0, "invalid_json": 0, "oversized": 0}
    examples = []
    with serial.Serial("COM3", 115200, timeout=.2) as port:
        end = time.monotonic() + 7
        while time.monotonic() < end:
            line = port.readline(513)
            if not line:
                continue
            if len(line) >= 513 and not line.endswith(b"\n"):
                counts["oversized"] += 1
                continue
            try:
                parsed = json.loads(line.decode("utf-8"))
                if isinstance(parsed, dict):
                    counts["valid_json"] += 1
                else:
                    counts["invalid_json"] += 1
            except UnicodeDecodeError:
                counts["invalid_utf8"] += 1
                if len(examples) < 12:
                    examples.append({"kind": "invalid_utf8", "length": len(line), "prefix_hex": line[:80].hex()})
            except json.JSONDecodeError:
                counts["invalid_json"] += 1
                if len(examples) < 12:
                    examples.append({"kind": "invalid_json", "length": len(line), "prefix_hex": line[:80].hex()})
    print(json.dumps({"counts": counts, "examples": examples}))


if __name__ == "__main__":
    main()
