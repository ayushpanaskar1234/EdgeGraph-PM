"""Generate example downloads from an existing SQLite session without writing to SQLite."""

import argparse
import sqlite3
import sys
from pathlib import Path
from io import BytesIO

from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.reports import KINDS, _line, _rows
from app.core.config import settings
from app.services.report_data import report_data
from app.services.report_pdf import render_pdf


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("session_id")
    parser.add_argument("--output", type=Path, default=Path("data/reports"))
    args = parser.parse_args()
    source = Path(settings.database_path).resolve().as_posix()
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{source}?mode=ro", uri=True))
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        with Session(engine) as db:
            data = report_data(db, args.session_id)
            pdf = render_pdf(data)
            text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
            required = ("Executive summary", "Monitoring session", "Temperature analysis", "Vibration analysis",
                        "Frequency analysis", "AI diagnostics", "Alert history", "Graph dependency analysis", "Limitations and conclusion")
            if not all(item in text for item in required):
                raise RuntimeError("PDF verification failed: missing report section")
            pdf_path = args.output / f"edgegraph-{args.session_id}-condition.pdf"
            pdf_path.write_bytes(pdf)
            print(f"PDF {pdf_path} pages={len(PdfReader(BytesIO(pdf)).pages)} bytes={len(pdf)}")
            for kind in KINDS:
                path = args.output / f"edgegraph-{args.session_id}-{kind}.csv"
                with path.open("w", encoding="utf-8", newline="") as file:
                    for row in _rows(db, kind, args.session_id, None, None):
                        file.write(_line(row))
                print(f"CSV {path} bytes={path.stat().st_size}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
