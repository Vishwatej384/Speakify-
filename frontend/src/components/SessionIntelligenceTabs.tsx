import React, { useEffect, useState } from 'react'
import {
  Bookmark,
  BookOpen,
  Calendar,
  Check,
  Clock,
  Download,
  GitBranch,
  History,
  ListChecks,
  Plus,
  RotateCcw,
  Trash2,
  Users,
  X,
} from 'lucide-react'
import { useToast } from '@/components/Toast'
import { apiRequest, getApiBaseUrl, getStoredToken } from '@/services/api'
import type { SpeechSession, TranscriptSegment } from '@/types'

interface Props {
  session: SpeechSession
  segments: TranscriptSegment[]
  onJumpAudio?: (timeSec: number) => void
  onRefreshSession: () => void
}

interface TimelineEvent {
  type: string
  timestamp: number
  label: string
}

interface BookmarkItem {
  id: string
  timestamp: number
  title: string
  note: string
  bookmark_type: string
}

interface DecisionItem {
  id: string
  title: string
  description: string
  speaker_label: string
  source_timestamp: number
  status: string
}

interface RevisionItem {
  id: string
  segment_id: string
  previous_text: string
  new_text: string
  previous_language: string
  new_language: string
  reason: string
  opt_in_dataset: boolean
  created_at: string
}

interface StudyPack {
  topic_summaries: Array<{ section: string; summary: string }>
  definitions: Array<{ term: string; definition: string; timestamp_label: string }>
  formulas: Array<{ expression: string; context: string; timestamp_label: string }>
  flashcards: Array<{ id: string; front: string; back: string }>
  practice_questions: Array<{
    id: string
    question: string
    suggested_answer: string
    verification_notice: string
  }>
}

function fmtSec(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

async function downloadAuthedFile(path: string, filename: string): Promise<void> {
  const token = getStoredToken()
  const base = getApiBaseUrl()
  const res = await fetch(`${base}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!res.ok) throw new Error('Download failed')
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export const SessionIntelligenceTabs: React.FC<Props> = ({
  session,
  segments,
  onJumpAudio,
  onRefreshSession,
}) => {
  const { notify } = useToast()
  const [tab, setTab] = useState<'timeline' | 'decisions' | 'study' | 'speakers'>('timeline')

  const [timeline, setTimeline] = useState<TimelineEvent[]>([])
  const [bookmarks, setBookmarks] = useState<BookmarkItem[]>([])
  const [bmTitle, setBmTitle] = useState('')
  const [bmNote, setBmNote] = useState('')

  const [decisions, setDecisions] = useState<DecisionItem[]>([])
  const [decTitle, setDecTitle] = useState('')
  const [decDesc, setDecDesc] = useState('')
  const [notesDraft, setNotesDraft] = useState(session.workspace_notes || '')
  const [agendaDraft, setAgendaDraft] = useState<Array<{ topic: string; done: boolean }>>(
    Array.isArray(session.agenda_json) ? session.agenda_json : []
  )
  const [agendaItemText, setAgendaItemText] = useState('')

  const [study, setStudy] = useState<StudyPack | null>(null)
  const [flippedCard, setFlippedCard] = useState<Record<string, boolean>>({})

  const [speakerStats, setSpeakerStats] = useState<
    Array<{ speaker_label: string; turns: number; speaking_sec: number; share_percent: number; overlap_turns: number }>
  >([])
  const [revisions, setRevisions] = useState<RevisionItem[]>([])
  const [retrainNotice, setRetrainNotice] = useState('')

  useEffect(() => {
    setNotesDraft(session.workspace_notes || '')
    setAgendaDraft(Array.isArray(session.agenda_json) ? session.agenda_json : [])
    setStudy(null)
    void loadTimelineAndBookmarks()
    void loadDecisions()
    void loadSpeakersAndRevisions()
  }, [session.id])

  const loadTimelineAndBookmarks = async () => {
    try {
      const [tlRes, bmRes] = await Promise.all([
        apiRequest<{ events: TimelineEvent[] }>(`/api/sessions/${session.id}/timeline`),
        apiRequest<{ bookmarks: BookmarkItem[] }>(`/api/sessions/${session.id}/bookmarks`),
      ])
      setTimeline(tlRes.events)
      setBookmarks(bmRes.bookmarks)
    } catch {
      // non-fatal
    }
  }

  const loadDecisions = async () => {
    try {
      const res = await apiRequest<{ decisions: DecisionItem[] }>(`/api/sessions/${session.id}/decisions`)
      setDecisions(res.decisions)
    } catch {
      // non-fatal
    }
  }

  const loadSpeakersAndRevisions = async () => {
    try {
      const [spRes, revRes] = await Promise.all([
        apiRequest<{
          speaker_stats: Array<{
            speaker_label: string
            turns: number
            speaking_sec: number
            share_percent: number
            overlap_turns: number
          }>
        }>(`/api/sessions/${session.id}/speaker-stats`),
        apiRequest<{ revisions: RevisionItem[]; retraining_notice: string }>(
          `/api/sessions/${session.id}/revisions`
        ),
      ])
      setSpeakerStats(spRes.speaker_stats)
      setRevisions(revRes.revisions)
      setRetrainNotice(revRes.retraining_notice)
    } catch {
      // non-fatal
    }
  }

  const addBookmark = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!bmTitle.trim()) return
    const ts = segments.length > 0 ? segments[segments.length - 1].start_time : 0
    await apiRequest(`/api/sessions/${session.id}/bookmarks`, {
      method: 'POST',
      body: JSON.stringify({ timestamp: ts, title: bmTitle.trim(), note: bmNote.trim() }),
    })
    setBmTitle('')
    setBmNote('')
    notify('Bookmark saved', 'success')
    void loadTimelineAndBookmarks()
  }

  const deleteBookmark = async (id: string) => {
    await apiRequest(`/api/bookmarks/${id}`, { method: 'DELETE' })
    void loadTimelineAndBookmarks()
  }

  const addDecision = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!decTitle.trim()) return
    await apiRequest(`/api/sessions/${session.id}/decisions`, {
      method: 'POST',
      body: JSON.stringify({
        title: decTitle.trim(),
        description: decDesc.trim() || decTitle.trim(),
        source_timestamp: segments[0]?.start_time || 0,
      }),
    })
    setDecTitle('')
    setDecDesc('')
    notify('Decision logged', 'success')
    void loadDecisions()
  }

  const setDecisionStatus = async (id: string, status: 'confirmed' | 'rejected') => {
    await apiRequest(`/api/decisions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    })
    void loadDecisions()
  }

  const saveWorkspace = async () => {
    await apiRequest(`/api/sessions/${session.id}/workspace`, {
      method: 'PATCH',
      body: JSON.stringify({ workspace_notes: notesDraft, agenda: agendaDraft }),
    })
    notify('Workspace notes & agenda saved', 'success')
  }

  const generateStudy = async () => {
    const res = await apiRequest<{ study: StudyPack }>(`/api/sessions/${session.id}/study`, {
      method: 'POST',
    })
    setStudy(res.study)
    notify('Study notes, flashcards & practice questions ready', 'success')
  }

  const revertRevision = async (segId: string, revId: string) => {
    await apiRequest(`/api/segments/${segId}/revert/${revId}`, { method: 'POST' })
    notify('Reverted segment to previous revision', 'success')
    onRefreshSession()
    void loadSpeakersAndRevisions()
  }

  return (
    <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-4 space-y-4">
      {/* Sub-navigation tabs */}
      <div className="flex flex-wrap gap-2 border-b border-[var(--border-subtle)] pb-2.5 text-xs">
        {[
          { id: 'timeline', label: `Timeline & Bookmarks (${bookmarks.length})`, icon: Clock },
          { id: 'decisions', label: `Decisions & Workspace (${decisions.length})`, icon: ListChecks },
          { id: 'study', label: 'Intelligent Study Mode', icon: BookOpen },
          { id: 'speakers', label: `Speakers & Revisions (${revisions.length})`, icon: Users },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as typeof tab)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
              tab === t.id
                ? 'bg-violet-600 text-white'
                : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <t.icon className="h-3.5 w-3.5" /> {t.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Timeline & Bookmarks */}
      {tab === 'timeline' && (
        <div className="space-y-4 text-xs">
          <form onSubmit={(e) => void addBookmark(e)} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={bmTitle}
              onChange={(e) => setBmTitle(e.target.value)}
              placeholder="Bookmark title (e.g., Architecture Tradeoff)"
              className="flex-1 min-w-[180px] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
            />
            <input
              type="text"
              value={bmNote}
              onChange={(e) => setBmNote(e.target.value)}
              placeholder="Optional note..."
              className="flex-1 min-w-[150px] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Bookmark
            </button>
          </form>

          {bookmarks.length > 0 && (
            <div className="space-y-1.5">
              <h4 className="font-semibold text-[var(--text-secondary)] flex items-center gap-1.5">
                <Bookmark className="h-3.5 w-3.5 text-amber-400" /> Saved Bookmarks
              </h4>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {bookmarks.map((b) => (
                  <div
                    key={b.id}
                    className="flex items-start justify-between rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5"
                  >
                    <div>
                      <button
                        type="button"
                        onClick={() => onJumpAudio?.(b.timestamp)}
                        className="font-mono text-amber-300 hover:underline mr-2"
                      >
                        [{fmtSec(b.timestamp)}]
                      </button>
                      <span className="font-semibold">{b.title}</span>
                      {b.note && <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">{b.note}</p>}
                    </div>
                    <button
                      type="button"
                      onClick={() => void deleteBookmark(b.id)}
                      aria-label="Remove bookmark"
                      className="text-rose-400 p-1"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div>
            <h4 className="font-semibold text-[var(--text-secondary)] mb-2 flex items-center gap-1.5">
              <GitBranch className="h-3.5 w-3.5 text-cyan-400" /> Interactive Event Timeline ({timeline.length})
            </h4>
            <div className="max-h-48 overflow-y-auto space-y-1.5 pr-1">
              {timeline.map((ev, i) => (
                <div
                  key={`${ev.type}-${i}`}
                  className="flex items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
                >
                  <button
                    type="button"
                    onClick={() => onJumpAudio?.(ev.timestamp)}
                    className="font-mono text-violet-300 hover:underline shrink-0"
                  >
                    {fmtSec(ev.timestamp)}
                  </button>
                  <span className="rounded bg-[var(--bg-elevated)] px-1.5 py-0.5 text-[10px] uppercase font-mono">
                    {ev.type.replace('_', ' ')}
                  </span>
                  <span className="truncate">{ev.label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: Decisions & Workspace */}
      {tab === 'decisions' && (
        <div className="space-y-4 text-xs">
          <form onSubmit={(e) => void addDecision(e)} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="text"
              value={decTitle}
              onChange={(e) => setDecTitle(e.target.value)}
              placeholder="Decision title..."
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
            />
            <input
              type="text"
              value={decDesc}
              onChange={(e) => setDecDesc(e.target.value)}
              placeholder="Context or rationale..."
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
            />
            <button
              type="submit"
              className="rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white"
            >
              + Add Decision
            </button>
          </form>

          <div className="space-y-2">
            {decisions.map((d) => (
              <div
                key={d.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5"
              >
                <div>
                  <span className="font-mono text-cyan-300 mr-2">[{fmtSec(d.source_timestamp)}]</span>
                  <span className="font-semibold">{d.title}</span>
                  <span className="ml-2 rounded bg-[var(--bg-elevated)] px-1.5 py-0.5 text-[10px] uppercase">
                    {d.status}
                  </span>
                  <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">{d.description}</p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void setDecisionStatus(d.id, 'confirmed')}
                    aria-label="Confirm decision"
                    className="p-1.5 rounded bg-emerald-500/15 text-emerald-300"
                  >
                    <Check className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void setDecisionStatus(d.id, 'rejected')}
                    aria-label="Reject decision"
                    className="p-1.5 rounded bg-rose-500/15 text-rose-300"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold">Shared Meeting Workspace Notes &amp; Agenda</h4>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    void downloadAuthedFile(
                      `/api/sessions/${session.id}/export/ics`,
                      `${session.title.slice(0, 24)}.ics`
                    )
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-cyan-300 font-medium"
                >
                  <Calendar className="h-3.5 w-3.5" /> Export .ics Follow-Ups
                </button>
                <button
                  type="button"
                  onClick={() => void saveWorkspace()}
                  className="rounded-lg bg-violet-600 px-3 py-1 font-semibold text-white"
                >
                  Save Workspace
                </button>
              </div>
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={agendaItemText}
                onChange={(e) => setAgendaItemText(e.target.value)}
                placeholder="Add agenda item..."
                className="flex-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
              />
              <button
                type="button"
                onClick={() => {
                  if (!agendaItemText.trim()) return
                  setAgendaDraft((prev) => [...prev, { topic: agendaItemText.trim(), done: false }])
                  setAgendaItemText('')
                }}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5"
              >
                Add Agenda
              </button>
            </div>
            {agendaDraft.map((item, idx) => (
              <label key={idx} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={item.done}
                  onChange={(e) =>
                    setAgendaDraft((prev) =>
                      prev.map((a, i) => (i === idx ? { ...a, done: e.target.checked } : a))
                    )
                  }
                  className="accent-violet-600"
                />
                <span className={item.done ? 'line-through opacity-60' : ''}>{item.topic}</span>
              </label>
            ))}

            <textarea
              rows={3}
              value={notesDraft}
              onChange={(e) => setNotesDraft(e.target.value)}
              placeholder="Meeting preparation, shared notes, or follow-up commentary..."
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5"
            />
          </div>
        </div>
      )}

      {/* Tab 3: Intelligent Study Mode */}
      {tab === 'study' && (
        <div className="space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => void generateStudy()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white"
            >
              <BookOpen className="h-3.5 w-3.5" /> Generate Study Pack
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  void downloadAuthedFile(
                    `/api/sessions/${session.id}/study/export?fmt=md`,
                    `study_${session.id.slice(0, 8)}.md`
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1"
              >
                <Download className="h-3 w-3" /> Markdown
              </button>
              <button
                type="button"
                onClick={() =>
                  void downloadAuthedFile(
                    `/api/sessions/${session.id}/study/export?fmt=pdf`,
                    `study_${session.id.slice(0, 8)}.pdf`
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1"
              >
                <Download className="h-3 w-3" /> PDF
              </button>
            </div>
          </div>

          {study && (
            <div className="space-y-4">
              {study.topic_summaries.length > 0 && (
                <div>
                  <h4 className="font-semibold text-violet-300 mb-1.5">Topic Summaries</h4>
                  <div className="space-y-1.5">
                    {study.topic_summaries.map((t, i) => (
                      <div key={i} className="rounded-lg bg-[var(--bg-surface)] p-2.5 border border-[var(--border-subtle)]">
                        <div className="font-semibold">{t.section}</div>
                        <p className="text-[var(--text-secondary)] mt-0.5">{t.summary}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {study.flashcards.length > 0 && (
                <div>
                  <h4 className="font-semibold text-cyan-300 mb-1.5">Interactive Flashcards (click to flip)</h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {study.flashcards.map((fc) => {
                      const flipped = Boolean(flippedCard[fc.id])
                      return (
                        <button
                          key={fc.id}
                          type="button"
                          onClick={() =>
                            setFlippedCard((p) => ({ ...p, [fc.id]: !p[fc.id] }))
                          }
                          className="text-left rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 hover:border-violet-500/50"
                        >
                          <div className="text-[10px] uppercase font-mono text-violet-300 mb-1">
                            {flipped ? 'Answer' : 'Question'}
                          </div>
                          <div>{flipped ? fc.back : fc.front}</div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}

              {study.practice_questions.length > 0 && (
                <div>
                  <h4 className="font-semibold text-amber-300 mb-1.5">
                    Practice Questions (AI-Generated — Verify Against Lecture Notes)
                  </h4>
                  <div className="space-y-1.5">
                    {study.practice_questions.map((pq) => (
                      <div key={pq.id} className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-2.5">
                        <div className="font-semibold">{pq.question}</div>
                        <p className="text-[11px] text-[var(--text-secondary)] mt-1">
                          Suggested: {pq.suggested_answer}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Tab 4: Speakers & Transcript Correction History */}
      {tab === 'speakers' && (
        <div className="space-y-4 text-xs">
          <div>
            <h4 className="font-semibold mb-2">Per-Speaker Statistics</h4>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {speakerStats.map((sp) => (
                <div
                  key={sp.speaker_label}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5"
                >
                  <div className="font-semibold text-violet-300">{sp.speaker_label}</div>
                  <div className="font-mono text-[11px] mt-1">
                    {sp.speaking_sec}s ({sp.share_percent}%) · {sp.turns} turns
                  </div>
                  {sp.overlap_turns > 0 && (
                    <div className="text-[10px] text-amber-300">{sp.overlap_turns} overlapping</div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold flex items-center gap-1.5">
                <History className="h-3.5 w-3.5 text-cyan-400" /> Transcript Correction History
              </h4>
              <button
                type="button"
                onClick={() =>
                  void downloadAuthedFile(
                    '/api/feedback-dataset/export',
                    'speakify_optin_corrections.jsonl'
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1"
              >
                <Download className="h-3 w-3" /> Export Opt-In Dataset (JSONL)
              </button>
            </div>
            {retrainNotice && (
              <p className="text-[11px] text-[var(--text-secondary)]">{retrainNotice}</p>
            )}
            {revisions.length === 0 ? (
              <p className="text-[var(--text-secondary)]">No manual edits recorded for this session yet.</p>
            ) : (
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {revisions.map((r) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 flex items-start justify-between gap-2"
                  >
                    <div className="space-y-0.5">
                      <div className="text-[10px] font-mono text-[var(--text-secondary)]">
                        {r.reason} · {r.previous_language.toUpperCase()} → {r.new_language.toUpperCase()}
                        {r.opt_in_dataset && ' · Opted-In'}
                      </div>
                      <div className="line-through text-rose-300/80">{r.previous_text}</div>
                      <div className="text-emerald-300">{r.new_text}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void revertRevision(r.segment_id, r.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] hover:border-violet-400 shrink-0"
                    >
                      <RotateCcw className="h-3 w-3" /> Revert
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
