"""Session export utilities supporting TXT, CSV, JSON, PDF, SRT, and VTT."""

from __future__ import annotations

import csv
import io
import json
from typing import Literal

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

ExportFormat = Literal["txt", "csv", "json", "pdf", "srt", "vtt"]


def _fmt_clock(sec: float) -> str:
    hrs = int(sec // 3600)
    mins = int((sec % 3600) // 60)
    secs = sec % 60
    return f"{hrs:02d}:{mins:02d}:{secs:06.3f}"


def _fmt_srt_time(sec: float) -> str:
    return _fmt_clock(sec).replace(".", ",")


def _fmt_vtt_time(sec: float) -> str:
    return _fmt_clock(sec)


def export_session(
    *,
    session_meta: dict,
    segments: list[dict],
    action_items: list[dict],
    summary: dict | None,
    fmt: ExportFormat,
) -> tuple[bytes, str, str]:
    """Return (file_bytes, media_type, filename_ext)."""
    title = str(session_meta.get("title", "Speakify Session"))

    if fmt == "txt":
        lines = [f"Speakify Transcript — {title}", f"Created: {session_meta.get('created_at', '')}", "=" * 60, ""]
        for s in segments:
            ts = f"[{int(s['start_time']//60):02d}:{int(s['start_time']%60):02d}]"
            lines.append(f"{ts} {s['speaker_label']} ({s['language']}): {s['text']}")
            if s.get("translated_text"):
                lines.append(f"    -> [{s.get('translation_language', '')}] {s['translated_text']}")
        if summary and summary.get("overview"):
            lines.extend(["", "--- Summary ---", summary["overview"]])
        return "\n".join(lines).encode("utf-8"), "text/plain; charset=utf-8", "txt"

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "seq",
                "start_time",
                "end_time",
                "speaker",
                "language",
                "code_switched",
                "confidence",
                "text",
                "translated_text",
                "overlapping_speech",
            ]
        )
        for s in segments:
            writer.writerow(
                [
                    s.get("seq_index", 0),
                    s.get("start_time", 0.0),
                    s.get("end_time", 0.0),
                    s.get("speaker_label", ""),
                    s.get("language", ""),
                    s.get("code_switched", False),
                    s.get("confidence", 0.0),
                    s.get("text", ""),
                    s.get("translated_text") or "",
                    s.get("overlapping_speech", False),
                ]
            )
        return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", "csv"

    if fmt == "json":
        payload = {
            "session": session_meta,
            "segments": segments,
            "summary": summary,
            "action_items": action_items,
        }
        return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"), "application/json", "json"

    if fmt == "srt":
        blocks: list[str] = []
        for idx, s in enumerate(segments, start=1):
            start = _fmt_srt_time(float(s.get("start_time", 0.0)))
            end = _fmt_srt_time(max(float(s.get("end_time", 0.0)), float(s.get("start_time", 0.0)) + 0.5))
            blocks.append(f"{idx}\n{start} --> {end}\n{s.get('speaker_label', 'Speaker 1')}: {s.get('text', '')}")
        return "\n\n".join(blocks).encode("utf-8"), "application/x-subrip; charset=utf-8", "srt"

    if fmt == "vtt":
        blocks = ["WEBVTT", ""]
        for s in segments:
            start = _fmt_vtt_time(float(s.get("start_time", 0.0)))
            end = _fmt_vtt_time(max(float(s.get("end_time", 0.0)), float(s.get("start_time", 0.0)) + 0.5))
            blocks.append(f"{start} --> {end}\n<v {s.get('speaker_label', 'Speaker 1')}>{s.get('text', '')}</v>\n")
        return "\n".join(blocks).encode("utf-8"), "text/vtt; charset=utf-8", "vtt"

    # PDF via ReportLab
    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter)
    width, height = letter
    y = height - 0.8 * inch
    c.setFont("Helvetica-Bold", 15)
    c.drawString(0.75 * inch, y, f"Speakify Transcript: {title[:70]}")
    y -= 0.28 * inch
    c.setFont("Helvetica", 9)
    c.drawString(0.75 * inch, y, f"Mode: {session_meta.get('inference_mode', 'adaptive')} | Created: {session_meta.get('created_at', '')}")
    y -= 0.35 * inch

    c.setFont("Helvetica", 10)
    for s in segments:
        line = f"[{int(s['start_time']//60):02d}:{int(s['start_time']%60):02d}] {s['speaker_label']}: {s['text']}"
        # Wrap long lines cleanly
        while line:
            chunk = line[:95]
            line = line[95:]
            if y < 0.8 * inch:
                c.showPage()
                y = height - 0.8 * inch
                c.setFont("Helvetica", 10)
            c.drawString(0.75 * inch, y, chunk)
            y -= 0.18 * inch
        y -= 0.05 * inch

    if summary and summary.get("overview"):
        if y < 1.4 * inch:
            c.showPage()
            y = height - 0.8 * inch
        c.setFont("Helvetica-Bold", 12)
        c.drawString(0.75 * inch, y, "Meeting Summary")
        y -= 0.22 * inch
        c.setFont("Helvetica", 10)
        overview = str(summary["overview"])
        while overview:
            c.drawString(0.75 * inch, y, overview[:95])
            overview = overview[95:]
            y -= 0.18 * inch

    c.save()
    return pdf_buf.getvalue(), "application/pdf", "pdf"
