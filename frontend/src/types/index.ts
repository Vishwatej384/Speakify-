export interface User {
  id: string;
  email: string;
  username: string;
  full_name: string;
  role: string;
  preferred_language: string;
  preferred_theme: 'dark' | 'light' | 'high-contrast';
  default_mode: 'fast' | 'balanced' | 'precision' | 'high_accuracy_recording' | 'adaptive' | 'accuracy' | 'fixed';
  created_at: string;
}

export interface DetectedEntity {
  entity_type: 'phone' | 'date' | 'time' | 'deadline' | 'number' | 'name' | 'low_confidence';
  text: string;
  start_char: number;
  end_char: number;
  confidence: number;
  needs_confirmation: boolean;
}

export interface WordTiming {
  word: string;
  start: number;
  end: number;
  probability: number;
}

export interface TranscriptSegment {
  id: string;
  session_id: string;
  seq_index: number;
  start_time: number;
  end_time: number;
  text: string;
  original_text: string;
  translated_text: string | null;
  translation_language: string | null;
  translation_uncertain: boolean;
  translation_note: string | null;
  language: string;
  language_confidence: number;
  language_uncertain: boolean;
  code_switched: boolean;
  unexpected_script?: boolean;
  unexpected_scripts_found?: string[];
  speaker_label: string;
  speaker_uncertain: boolean;
  speaker_color?: string;
  overlapping_speech: boolean;
  confidence: number;
  is_final: boolean;
  is_edited: boolean;
  entities: DetectedEntity[];
  words: WordTiming[];
  inference_mode: string;
  inference_ms: number;
  snr_db: number;
}

export interface SpeechSession {
  id: string;
  title: string;
  session_purpose?: string;
  template_id?: string | null;
  source_type: 'live_mic' | 'file_upload' | 'demo';
  status: 'idle' | 'live' | 'paused' | 'completed' | 'failed';
  inference_mode: 'fast' | 'balanced' | 'precision' | 'high_accuracy_recording' | 'adaptive' | 'accuracy' | 'fixed';
  language_mode: string;
  language_constraint_mode?: 'single' | 'constrained_multi' | 'unrestricted';
  expected_languages?: string[];
  primary_language?: string;
  expected_speaker_count?: number | null;
  translation_target: string | null;
  noise_suppression: boolean;
  diarization_enabled: boolean;
  recording_consent: boolean;
  has_recording: boolean;
  room_code: string | null;
  is_demo: boolean;
  duration_sec: number;
  avg_latency_ms: number;
  asr_backend_used: string;
  asr_model_used: string;
  workspace_notes?: string;
  agenda_json?: Array<{ topic: string; done: boolean }>;
  segment_count?: number;
  created_at: string;
  updated_at?: string;
}

export interface SpeakerProfile {
  speaker_key: string;
  display_name: string;
  color_hex: string;
}

export interface MeetingSummary {
  overview: string;
  discussion_points: Array<{ text: string; speaker?: string; timestamp_label?: string; timestamp?: number }>;
  decisions: Array<{ text: string; speaker?: string; timestamp_label?: string; timestamp?: number }>;
  unresolved_issues: Array<{ text: string; speaker?: string; timestamp_label?: string; timestamp?: number }>;
  questions: Array<{ text: string; speaker?: string; timestamp_label?: string; timestamp?: number }>;
  follow_ups: Array<{ text: string; speaker?: string; timestamp_label?: string; timestamp?: number }>;
  generator_type: string;
}

export interface ActionItem {
  id: string;
  session_id: string;
  task: string;
  assignee: string;
  deadline: string;
  priority: 'low' | 'medium' | 'high';
  status: 'pending_confirmation' | 'in_progress' | 'completed';
  source_timestamp: number;
  source_quote: string;
  created_at: string;
}

export interface VocabularyTerm {
  id: string;
  term: string;
  category: 'participant' | 'college' | 'project' | 'technical' | 'regional' | 'phrase';
  language: string;
  phonetic_hint: string | null;
  created_at: string;
}

export interface AudioMetrics {
  rms: number;
  peak: number;
  snr_db: number;
  noise_floor_db: number;
  clipping_ratio: number;
  speech_probability: number;
  is_speech: boolean;
  overlap_score: number;
  overlapping_speech: boolean;
  quality_label: string;
}

export interface EngineTelemetry {
  mode: string;
  preprocess_mode?: string;
  target_window_sec: number;
  current_buffer_sec: number;
  queue_depth: number;
  cpu_percent: number;
  ram_percent: number;
  snr_db: number;
  last_preprocessing_ms?: number;
  last_inference_ms: number;
  last_e2e_latency_ms?: number;
  last_confidence: number;
  last_rtf?: number;
  reprocess_count: number;
  partial_count: number;
  final_count: number;
  hallucinations_filtered?: number;
  delayed_processing?: boolean;
  active_language?: string;
  strategy_reason: string;
}

export interface BenchmarkRun {
  id: string;
  name: string;
  experiment_type: string;
  is_synthetic_fixture: boolean;
  config: Record<string, unknown>;
  metrics: {
    wer: number;
    raw_wer?: number;
    cer: number;
    critical_info_accuracy: number;
    language_accuracy: number;
    der: number | null;
    median_latency_ms: number;
    p95_latency_ms: number;
    median_e2e_ms?: number;
    p95_e2e_ms?: number;
    rtf: number;
    avg_cpu_percent: number;
    peak_memory_mb: number;
    audio_duration_sec: number;
    segments_evaluated: number;
    wrong_language_rate?: number;
    unexpected_script_rate?: number;
    hallucinations_filtered?: number;
    evaluation_split?: string;
  };
  hardware: Record<string, unknown>;
  notes: string;
  created_at: string;
}

export interface HardwareProfile {
  os_name: string;
  os_version: string;
  architecture: string;
  cpu_brand: string;
  cpu_vendor?: string;
  cpu_cores_physical: number;
  cpu_cores_logical: number;
  ram_total_gb: number;
  ram_available_gb?: number;
  free_disk_gb?: number;
  is_apple_silicon: boolean;
  gpu_vendor?: string;
  gpu_name?: string;
  gpu_vram_gb?: number;
  mlx_available: boolean;
  cuda_available: boolean;
  whisper_cpp_available?: boolean;
  acceleration_verified?: boolean;
  available_backends?: string[];
  installed_models?: string[];
  recommended_backend: string;
  recommended_model: string;
  recommended_compute_type: string;
  ollama_installed: boolean;
  notes?: string[];
}
