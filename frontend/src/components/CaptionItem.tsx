import React, { useState } from 'react'
import { AlertTriangle, Bookmark, Check, Edit3, Play, RefreshCw, Sparkles, X } from 'lucide-react'
import type { DetectedEntity, TranscriptSegment } from '@/types'

const SPEAKER_SHAPES = ['●', '▲', '■', '◆', '★', '✚']
function speakerShape(label: string): string {
  let sum = 0
  for (let i = 0; i < label.length; i++) sum += label.charCodeAt(i)
  return SPEAKER_SHAPES[sum % SPEAKER_SHAPES.length]
}

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

const ENTITY_STYLES: Record<string, string> = {
  deadline: 'bg-amber-500/20 text-amber-300 border-b border-amber-400',
  date: 'bg-cyan-500/15 text-cyan-300 border-b border-cyan-400/70',
  time: 'bg-cyan-500/15 text-cyan-300 border-b border-cyan-400/70',
  phone: 'bg-emerald-500/15 text-emerald-300 border-b border-emerald-400/70',
  number: 'bg-violet-500/20 text-violet-300 border-b border-violet-400/70',
  name: 'bg-indigo-500/20 text-indigo-300 border-b border-indigo-400/70',
  low_confidence: 'bg-rose-500/20 text-rose-300 underline decoration-wavy decoration-rose-400',
}

function renderHighlightedText(text: string, entities: DetectedEntity[]): React.ReactNode {
  if (!entities || entities.length === 0) return text
  const sorted = [...entities]
    .filter((e) => e.start_char >= 0 && e.end_char <= text.length && e.start_char < e.end_char)
    .sort((a, b) => a.start_char - b.start_char)

  const parts: React.ReactNode[] = []
  let cursor = 0
  sorted.forEach((ent, idx) => {
    if (ent.start_char < cursor) return
    if (ent.start_char > cursor) {
      parts.push(text.slice(cursor, ent.start_char))
    }
    const cls = ENTITY_STYLES[ent.entity_type] || 'bg-slate-700/40'
    parts.push(
      <span
        key={`${ent.start_char}-${idx}`}
        title={`${ent.entity_type} (conf: ${Math.round(ent.confidence * 100)}%)`}
        className={`px-1 rounded ${cls}`}
      >
        {text.slice(ent.start_char, ent.end_char)}
      </span>
    )
    cursor = ent.end_char
  })
  if (cursor < text.length) {
    parts.push(text.slice(cursor))
  }
  return parts
}

interface CaptionItemProps {
  segment: TranscriptSegment
  translationLayout?: 'stacked' | 'side-by-side'
  fontSizePx?: number
  speakerColorMap?: Record<string, string>
  onEdit?: (
    segmentId: string,
    newText: string,
    speakerLabel?: string,
    meta?: { language?: string; optInDataset?: boolean }
  ) => Promise<void>
  onBookmark?: (segment: TranscriptSegment) => void
  onJumpAudio?: (timeSec: number) => void
  readOnly?: boolean
}

export const CaptionItem: React.FC<CaptionItemProps> = ({
  segment,
  translationLayout = 'stacked',
  fontSizePx = 15,
  speakerColorMap = {},
  onEdit,
  onBookmark,
  onJumpAudio,
  readOnly = false,
}) => {
  const [editing, setEditing] = useState(false)
  const [draftText, setDraftText] = useState(segment.text)
  const [draftLang, setDraftLang] = useState(segment.language)
  const [optInDataset, setOptInDataset] = useState(false)
  const [saving, setSaving] = useState(false)

  const color =
    segment.speaker_color ||
    speakerColorMap[segment.speaker_label] ||
    (segment.speaker_label === 'Speaker unclear' ? '#64748B' : '#8B5CF6')

  const handleSave = async () => {
    if (!onEdit || !draftText.trim()) return
    setSaving(true)
    try {
      await onEdit(segment.id, draftText.trim(), segment.speaker_label, {
        language: draftLang,
        optInDataset,
      })
      setEditing(false)
    } finally {
      setSaving(false)
    }
  }

  const confPct = Math.round(segment.confidence * 100)
  const lowConf = segment.confidence > 0 && segment.confidence < 0.65

  return (
    <article
      className={`rounded-xl border p-3.5 transition ${
        segment.overlapping_speech
          ? 'border-amber-500/50 bg-amber-500/5'
          : lowConf
            ? 'border-rose-500/35 bg-[var(--bg-surface)]'
            : 'border-[var(--border-subtle)] bg-[var(--bg-surface)]'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold text-white"
            style={{ backgroundColor: color }}
          >
            <span aria-hidden="true" className="text-[10px]">
              {speakerShape(segment.speaker_label)}
            </span>
            {segment.speaker_label}
            {segment.speaker_uncertain && (
              <span title="Speaker attribution uncertain" className="opacity-85">
                (?)
              </span>
            )}
          </span>

          <button
            type="button"
            onClick={() => onJumpAudio?.(segment.start_time)}
            disabled={!onJumpAudio}
            className="inline-flex items-center gap-1 font-mono text-[11px] text-[var(--text-secondary)] hover:text-violet-400 disabled:hover:text-[var(--text-secondary)]"
            title={onJumpAudio ? 'Jump audio playback to this timestamp' : undefined}
          >
            {onJumpAudio && <Play className="h-3 w-3" />}
            {formatTime(segment.start_time)}–{formatTime(segment.end_time)}
          </button>

          <span className="rounded-md bg-[var(--bg-elevated)] px-2 py-0.5 text-[11px] font-mono uppercase text-[var(--text-secondary)]">
            {segment.code_switched ? `${segment.language}+MIX` : segment.language}
          </span>

          {segment.language_uncertain && (
            <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
              Lang uncertain
            </span>
          )}

          {segment.unexpected_script && (
            <span
              title={`Unexpected script detected: ${(segment.unexpected_scripts_found || []).join(', ')}`}
              className="rounded-md bg-rose-500/20 px-2 py-0.5 text-[11px] font-medium text-rose-300"
            >
              Unexpected script ({(segment.unexpected_scripts_found || []).join(', ')})
            </span>
          )}

          {segment.is_edited && (
            <span className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
              <Check className="h-3 w-3" /> Confirmed
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {segment.inference_ms > 0 && (
            <span className="text-[11px] font-mono text-[var(--text-secondary)]">
              {Math.round(segment.inference_ms)}ms
            </span>
          )}
          <span
            className={`rounded-md px-2 py-0.5 text-[11px] font-mono ${
              confPct >= 80
                ? 'bg-emerald-500/15 text-emerald-400'
                : confPct >= 62
                  ? 'bg-amber-500/15 text-amber-400'
                  : 'bg-rose-500/15 text-rose-400'
            }`}
          >
            {confPct}% conf
          </span>
          {!readOnly && onBookmark && segment.is_final && (
            <button
              type="button"
              onClick={() => onBookmark(segment)}
              aria-label="Bookmark caption moment"
              title="Save timestamp bookmark"
              className="p-1 rounded-lg text-[var(--text-secondary)] hover:text-amber-400 hover:bg-[var(--bg-elevated)]"
            >
              <Bookmark className="h-3.5 w-3.5" />
            </button>
          )}
          {!readOnly && onEdit && segment.is_final && !editing && (
            <button
              type="button"
              onClick={() => {
                setDraftText(segment.text)
                setDraftLang(segment.language)
                setEditing(true)
              }}
              aria-label="Edit and confirm caption"
              className="p-1 rounded-lg text-[var(--text-secondary)] hover:text-violet-400 hover:bg-[var(--bg-elevated)]"
            >
              <Edit3 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {segment.overlapping_speech && (
        <div className="mb-2 flex items-center gap-2 rounded-lg bg-amber-500/15 px-3 py-1.5 text-xs text-amber-300">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>Overlapping speech detected — please confirm this statement.</span>
        </div>
      )}

      {editing ? (
        <div className="space-y-2">
          <textarea
            value={draftText}
            onChange={(e) => setDraftText(e.target.value)}
            rows={2}
            className="w-full rounded-lg border border-violet-500/50 bg-[var(--bg-app)] p-2.5 text-sm focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-3">
              <label className="inline-flex items-center gap-1.5">
                <span className="text-[var(--text-secondary)]">Lang:</span>
                <select
                  value={draftLang}
                  onChange={(e) => setDraftLang(e.target.value)}
                  className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-0.5 text-xs"
                >
                  <option value="en">EN</option>
                  <option value="te">TE</option>
                  <option value="hi">HI</option>
                  <option value="ta">TA</option>
                </select>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={optInDataset}
                  onChange={(e) => setOptInDataset(e.target.checked)}
                  className="accent-violet-600"
                />
                <span>Opt-in to local evaluation dataset</span>
              </label>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-3 py-1 text-xs"
              >
                <X className="h-3.5 w-3.5" /> Cancel
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave()}
                className="inline-flex items-center gap-1 rounded-lg bg-violet-600 px-3 py-1 text-xs font-medium text-white"
              >
                <Check className="h-3.5 w-3.5" /> {saving ? 'Saving...' : 'Confirm Edit'}
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div
          className={
            translationLayout === 'side-by-side' &&
            (segment.translated_text || segment.translation_note)
              ? 'grid grid-cols-1 md:grid-cols-2 gap-4'
              : 'space-y-2'
          }
        >
          <p style={{ fontSize: `${fontSizePx}px` }} className="leading-relaxed break-words">
            {renderHighlightedText(segment.text, segment.entities)}
          </p>

          {(segment.translated_text || segment.translation_note) && (
            <div
              className={`${
                translationLayout === 'side-by-side'
                  ? 'md:border-l md:border-[var(--border-subtle)] md:pl-4'
                  : 'border-t border-[var(--border-subtle)] pt-2'
              }`}
            >
              <div className="flex items-center gap-1.5 text-[11px] font-medium text-cyan-400 mb-0.5">
                <Sparkles className="h-3 w-3" />
                <span>Translation ({segment.translation_language?.toUpperCase()})</span>
                {segment.translation_uncertain && (
                  <span className="text-amber-400">(Uncertain)</span>
                )}
              </div>
              {segment.translated_text ? (
                <p
                  style={{ fontSize: `${Math.max(13, fontSizePx - 1)}px` }}
                  className="text-[var(--text-secondary)] leading-relaxed"
                >
                  {segment.translated_text}
                </p>
              ) : (
                <p className="text-xs text-amber-400/90 flex items-center gap-1.5">
                  <RefreshCw className="h-3 w-3" />
                  {segment.translation_note}
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </article>
  )
}
