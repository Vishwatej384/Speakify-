"""RFC 5545 .ics calendar exporter triggered ONLY by explicit user export actions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def _ics_escape(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def build_ics_calendar(
    session_title: str,
    action_items: list[dict],
    decisions: list[dict] | None = None,
) -> bytes:
    """Build a standard .ics calendar payload for confirmed follow-ups & action deadlines."""
    now_utc = datetime.now(UTC)
    stamp = now_utc.strftime("%Y%m%dT%H%M%SZ")
    default_start = (now_utc + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Speakify V2//Meeting Workspace Export//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]

    for idx, item in enumerate(action_items):
        dt_start = (default_start + timedelta(days=idx % 5)).strftime("%Y%m%dT%H%M%SZ")
        dt_end = (default_start + timedelta(days=idx % 5, minutes=30)).strftime("%Y%m%dT%H%M%SZ")
        uid = f"speakify-action-{item.get('id', idx)}@speakify.local"
        summary = _ics_escape(f"[Action] {item.get('task', 'Follow-up')}")
        desc = _ics_escape(
            f"Session: {session_title}\nAssignee: {item.get('assignee', 'Unspecified')}\n"
            f"Deadline noted: {item.get('deadline', 'Unspecified')}\nQuote: {item.get('source_quote', '')}"
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{dt_start}",
                f"DTEND:{dt_end}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{desc}",
                "END:VEVENT",
            ]
        )

    for idx, dec in enumerate(decisions or []):
        dt_start = default_start.strftime("%Y%m%dT%H%M%SZ")
        dt_end = (default_start + timedelta(minutes=15)).strftime("%Y%m%dT%H%M%SZ")
        uid = f"speakify-decision-{dec.get('id', idx)}@speakify.local"
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{dt_start}",
                f"DTEND:{dt_end}",
                f"SUMMARY:{_ics_escape('[Decision] ' + dec.get('title', 'Decision'))}",
                f"DESCRIPTION:{_ics_escape(dec.get('description', ''))}",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
