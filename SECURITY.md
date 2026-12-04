# Security Policy

## Local-First Privacy Architecture
- **Password Storage**: User passwords are salted and hashed using `bcrypt` (cost factor 12). Plaintext passwords are never persisted.
- **Session Tokens & WebSocket Tickets**: REST API calls authenticate via HS256 `PyJWT` Bearer tokens. Live WebSockets (`/ws/transcribe` and `/ws/rooms` host role) request a short-lived (60s TTL), single-use connection ticket via `POST /api/auth/ws-ticket` so long-lived JWTs stay out of WebSocket query strings.
- **SQLite Storage Transparency**: Local transcripts, sessions, bookmarks, and preferences reside in a local SQLite database (`data/speakify.db` by default). Note that SQLite files are stored on disk without transparent database-level encryption unless host disk encryption (such as macOS FileVault or Linux LUKS) is enabled.
- **Microphone & Audio Recording Consent**: Microphone capture never starts automatically without explicit user consent, and persistent WAV recording remains off unless explicitly enabled per session.
- **Prompt Injection Defense in RAG**: Retrieved transcript excerpts are treated strictly as untrusted historical speech data inside `<untrusted_transcript_data>` delimiters, with common instruction-override strings sanitized before local LLM prompting.
- **Production Configuration**: Setting `SPEAKIFY_ENV=production` rejects the default dev JWT secret placeholder and requires a strong random `SPEAKIFY_SECRET_KEY`.

## Supported Dependency Auditing
Run `pip-audit --desc` in `backend/.venv` to verify Python dependencies against known OSV/PyPI advisories.

## Reporting a Vulnerability
If you discover a security issue in Speakify, please avoid posting exploit details in public issues before remediation. Contact the repository maintainer via GitHub Security Advisories at `https://github.com/Vishwatej384/Speakify-`.
