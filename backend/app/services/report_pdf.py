"""Offline ReportLab rendering of a saved-session condition report."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#102037")
CYAN = colors.HexColor("#087e9b")
GREY = colors.HexColor("#546477")


def _fmt(value, digits=2):
    return "NOT AVAILABLE" if value is None else f"{value:,.{digits}f}"


def _chart(points, axis, title, unit, markers=()):
    values = [(row[0], row[axis]) for row in points if row[axis] is not None]
    if len(values) < 2:
        return None
    left, bottom, width, height = 37, 23, 455, 105
    lo_x, hi_x = values[0][0], values[-1][0]
    lo_y, hi_y = min(v for _, v in values), max(v for _, v in values)
    if lo_x == hi_x:
        return None
    if lo_y == hi_y:
        lo_y -= 1
        hi_y += 1
    drawing = Drawing(510, 145)
    drawing.add(Line(left, bottom, left, bottom + height, strokeColor=GREY))
    drawing.add(Line(left, bottom, left + width, bottom, strokeColor=GREY))
    coords = []
    for x, y in values:
        coords.extend((left + width * (x - lo_x) / (hi_x - lo_x), bottom + height * (y - lo_y) / (hi_y - lo_y)))
    drawing.add(PolyLine(coords, strokeColor=CYAN, strokeWidth=1.2))
    for timestamp, kind in markers:
        if lo_x <= timestamp <= hi_x:
            x = left + width * (timestamp - lo_x) / (hi_x - lo_x)
            marker_color = colors.HexColor("#be123c") if kind == "VIBRATION_ANOMALY" else colors.HexColor("#b45309") if kind == "TEMPERATURE_WARNING" else GREY if kind == "TEMPERATURE_INTERRUPTED" else colors.HexColor("#15803d")
            drawing.add(Line(x, bottom, x, bottom + height, strokeColor=marker_color, strokeWidth=.8))
    drawing.add(String(left, 132, title, fontSize=9, fillColor=NAVY))
    drawing.add(String(left, 6, f"Source time {lo_x / 1000:.1f}–{hi_x / 1000:.1f} s", fontSize=7, fillColor=GREY))
    drawing.add(String(0, bottom + height, f"{hi_y:.1f}", fontSize=7, fillColor=GREY))
    drawing.add(String(0, bottom, f"{lo_y:.1f}", fontSize=7, fillColor=GREY))
    drawing.add(String(left + width - 30, 132, unit, fontSize=7, fillColor=GREY))
    return drawing


def render_pdf(data: dict) -> bytes:
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = NAVY
    styles["Heading1"].textColor = NAVY
    styles["Heading2"].textColor = CYAN
    styles["Normal"].leading = 14
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=19 * mm, rightMargin=19 * mm,
                            topMargin=19 * mm, bottomMargin=18 * mm, title="EdgeGraph-PM Machine Condition Monitoring Report")
    story = []
    para = lambda text, style="Normal": Paragraph(escape(str(text)), styles[style])
    def section(title):
        story.extend((Spacer(1, 12), para(title, "Heading2"), HRFlowable(width="100%", thickness=.5, color=colors.HexColor("#b6c7d5")), Spacer(1, 7)))
    def table(headers, rows):
        cells = [[para(item) for item in headers]] + [[para(item) for item in row] for row in rows]
        view = Table(cells, repeatRows=1, hAlign="LEFT", colWidths=[(A4[0] - 38 * mm) / len(headers)] * len(headers))
        view.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                  ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef3f7")]),
                                  ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                                  ("TOPPADDING", (0, 0), (-1, -1), 6)]))
        story.append(view)
    parent = data["session"]
    story.extend((Spacer(1, 60), para("EdgeGraph-PM", "Title"), para("Machine Condition Monitoring Report", "Heading1"),
                  para("Academic Monitoring Prototype"), Spacer(1, 22)))
    table(["Field", "Recorded value"], [("Machine ID", parent.machine_id), ("Session ID", parent.session_id),
        ("Source", parent.source), ("Generated UTC", data["generated_at"])])
    story.append(Spacer(1, 20))
    story.append(para("Saved observations and model assessments are descriptive. Potential graph impacts are not downstream failures or probabilities."))
    section("1. Executive summary")
    story.append(para(f"{data['vibration_count']} vibration readings, {data['temperature_count']} temperature readings, "
        f"{data['valid_windows']} valid and {data['invalid_windows']} invalid or incomplete feature windows. "
        f"{data['normal_count']} NORMAL and {data['anomaly_count']} ANOMALY saved inferences; "
        f"{data['confirmed_count']} confirmed anomaly events. Source: {parent.source}."))
    section("2. Monitoring session")
    table(["Field", "Value"], [("Started UTC", parent.started_at), ("Ended UTC", parent.ended_at or "NOT AVAILABLE — session not ended"),
        ("Duration", f"{_fmt(data['duration_s'])} s" if data['duration_s'] is not None else "NOT AVAILABLE — session still open"),
        ("Selected UTC range", f"{data['range'][0] or 'session start'} to {data['range'][1] or 'session end'}"),
        ("Final status", parent.status), ("Termination reason", parent.termination_reason or "NOT AVAILABLE")])
    section("3. Temperature analysis")
    stats = data["temperature_stats"]
    table(["Statistic", "Recorded value"], [("Reading count", stats["count"]),
        ("Minimum", f"{_fmt(stats['min'])} °C"), ("Maximum", f"{_fmt(stats['max'])} °C"),
        ("Mean", f"{_fmt(stats['mean'])} °C"), ("Warning notifications", data["temperature_warning_count"])])
    chart = _chart(data["temperature_chart"], 1, "Recorded temperature (vertical lines: warning / recovery / interruption)", "°C", data["temperature_markers"])
    if chart:
        story.extend((Spacer(1, 8), chart, para("Chart uses a bounded, extrema-preserving sample of saved readings.")))
    else:
        story.append(para("Temperature chart NOT AVAILABLE — fewer than two recorded values."))
    thresholds = [(row.occurred_at, row.payload.get("threshold_c")) for row in data["notifications"]
                  if row.event_type == "TEMPERATURE_WARNING" and row.payload.get("threshold_c") is not None]
    story.append(para("Historical warning thresholds: " + (", ".join(f"{time}: {value} °C" for time, value in thresholds) if thresholds else
        "NOT AVAILABLE — no saved warning configuration or event threshold. Current settings were not substituted.")))
    if parent.source == "LIVE_HARDWARE":
        story.append(para("EXPERIMENTAL — UNCALIBRATED TEMPERATURE. Recorded warning thresholds are not verified overheating limits."))
    section("4. Vibration analysis")
    story.append(para(f"{data['vibration_count']} X/Y/Z readings; effective source-time sampling rate: {_fmt(data['effective_rate_hz'])} Hz."))
    table(["Axis", "Minimum (g)", "Maximum (g)", "Mean (g)"], [(axis.upper(), _fmt(stats["min"], 3),
        _fmt(stats["max"], 3), _fmt(stats["mean"], 3)) for axis, stats in data["vibration_axis_stats"].items()])
    for axis, index in (("X", 1), ("Y", 2), ("Z", 3)):
        chart = _chart(data["vibration_chart"], index, f"Recorded {axis} acceleration", "g", data["vibration_markers"])
        if chart:
            story.append(chart)
    if data["vibration_count"] < 2:
        story.append(para("Vibration charts NOT AVAILABLE — fewer than two recorded values."))
    for schema, axes in data["feature_stats"].items():
        story.append(para(f"Feature schema {schema}; statistics use READY windows only.", "Heading3"))
        table(["Axis", "Dynamic RMS mean (g)", "Peak-to-peak mean (g)", "Dominant frequency mean (Hz)"],
            [(axis.upper(), _fmt(values["dynamic_rms_g"]["mean"], 3), _fmt(values["peak_to_peak_g"]["mean"], 3),
              _fmt(values["dominant_frequency_hz"]["mean"])) for axis, values in axes.items()])
    if not data["feature_stats"]:
        story.append(para("Feature statistics NOT AVAILABLE — no valid saved windows."))
    section("5. Frequency analysis")
    story.append(para("Dominant frequencies above come from saved feature windows. Historical FFT spectra were not persisted; a frequency spectrum chart is NOT AVAILABLE. Sampling gaps or invalid windows are excluded from feature statistics."))
    section("6. AI diagnostics")
    table(["Model", "Version", "Provenance", "Feature contract"], [(a, b, c or "NOT AVAILABLE", d or "NOT AVAILABLE") for a, b, c, d in data["models"]] or
          [("NOT AVAILABLE", "NOT AVAILABLE", "No saved inference", "NOT AVAILABLE")])
    score = data["score_stats"]
    story.append(para(f"Saved predictions: {data['normal_count']} NORMAL, {data['anomaly_count']} ANOMALY. "
        f"Decision score min {_fmt(score['min'], 4)}, max {_fmt(score['max'], 4)}, mean {_fmt(score['mean'], 4)}. "
        "Historical scores do not describe current inference availability or fault-detection accuracy."))
    section("7. Alert history")
    alert_rows = [(row.payload.get("event_type", row.event_type), row.occurred_at,
                   row.payload.get("resolved_at") or (row.occurred_at if row.status == "RESOLVED" else "—"),
                   row.status, row.payload.get("measured_values", {}).get("termination_reason") or "—") for row in data["notifications"]]
    alert_rows += [("VIBRATION_ANOMALY", row.confirmed_at, row.payload.get("resolved_at") or "—", row.status,
                    row.payload.get("resolution_reason") or "—") for row in data["events"]]
    table(["Event", "Triggered UTC", "Resolved UTC", "Status", "Interruption reason"], alert_rows or
          [("NOT AVAILABLE", "—", "—", "—", "No saved alerts for this session")])
    section("8. Graph dependency analysis")
    story.append(para("Configured dependency edges at report generation; historical impact snapshots below retain their saved graph version."))
    table(["Origin", "Downstream virtual machine", "Configured weight"], [(a, f"{b} · {name}", _fmt(weight, 3))
        for a, b, weight, name in data["edges"]] or [("NOT AVAILABLE", "—", "—")])
    impact_rows = [(row.source_machine_id, item.get("machine_id", "—"), " → ".join(item.get("strongest_path", [])),
                    _fmt(item.get("dependency_impact_index"), 3), row.source) for row in data["impacts"]
                   for item in (row.payload or {}).get("affected", []) if item.get("relationship") != "SOURCE"]
    if impact_rows:
        table(["Origin", "Potentially affected", "Path", "Impact index", "Source"], impact_rows)
    else:
        story.append(para("Historical impact indices NOT AVAILABLE — no saved affected-node snapshot for this session."))
    section("9. Limitations and conclusion")
    story.append(para("This report uses saved session records only. Chart points are downsampled with extrema retained; counts and statistics use all matching saved rows. "
        "Temperature and vibration are independent streams. Physical temperature is uncalibrated. Normal-only evaluation cannot establish fault detection accuracy. "
        "An interrupted alert is not a measured recovery. Dependency impact indices describe configured potential effects on virtual machines, not failure probabilities."))
    def page(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#c1cbd5"))
        canvas.line(19 * mm, 16 * mm, A4[0] - 19 * mm, 16 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(19 * mm, 11 * mm, "EdgeGraph-PM · Academic Monitoring Prototype")
        canvas.drawRightString(A4[0] - 19 * mm, 11 * mm, f"Page {document.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buffer.getvalue()
