# Database Schema (SQLAlchemy Async — SQLite & PostgreSQL Compatible)

Defined in `backend/app/database/models.py`:

- **`users`**: `id`, `email`, `username`, `full_name`, `password_hash` (bcrypt), `role`, `preferred_language`, `preferred_theme`, `default_mode`, `is_active`, timestamps.
- **`privacy_settings`**: `id`, `user_id` (FK), `offline_only`, `recording_enabled_by_default`, `retention_days`, `allow_telemetry`.
- **`speech_sessions`**: `id`, `user_id` (FK), `title`, `source_type` (`live_mic` | `file_upload` | `demo`), `status`, `inference_mode`, `language_mode`, `translation_target`, `noise_suppression`, `diarization_enabled`, `recording_consent`, `recording_path`, `room_code`, `is_demo`, `duration_sec`, `avg_latency_ms`, `asr_backend_used`, `asr_model_used`, `created_at`, `expires_at`.
- **`transcript_segments`**: `id`, `session_id` (FK), `seq_index`, `start_time`, `end_time`, `text`, `original_text`, `translated_text`, `translation_language`, `translation_uncertain`, `translation_note`, `language`, `language_confidence`, `language_uncertain`, `code_switched`, `speaker_label`, `speaker_uncertain`, `overlapping_speech`, `confidence`, `is_final`, `is_edited`, `entities_json`, `words_json`, `inference_mode`, `inference_ms`, `snr_db`.
- **`speaker_profiles`**: `id`, `session_id` (FK), `speaker_key`, `display_name`, `color_hex`.
- **`action_items`**: `id`, `session_id` (FK), `user_id` (FK), `task`, `assignee`, `deadline`, `priority`, `status`, `source_timestamp`, `source_quote`.
- **`meeting_summaries`**: `id`, `session_id` (FK), `overview`, `discussion_points_json`, `decisions_json`, `unresolved_issues_json`, `questions_json`, `follow_ups_json`, `generator_type`.
- **`vocabulary_terms`**: `id`, `user_id` (FK), `term`, `category`, `language`, `phonetic_hint`.
- **`benchmark_runs`**: `id`, `user_id` (FK), `name`, `experiment_type`, `is_synthetic_fixture`, `config_json`, `metrics_json`, `hardware_json`, `notes`.

## Switching to PostgreSQL
Update `SPEAKIFY_DATABASE_URL` in `.env` to a PostgreSQL async driver URL (e.g., `postgresql+asyncpg://user:pass@localhost:5432/speakify`) and install `asyncpg`.
