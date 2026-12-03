import React, { useEffect, useRef, useState } from 'react'
import {
  ArrowLeftRight,
  CheckSquare,
  Download,
  FileText,
  Pencil,
  Search,
  Sparkles,
  Trash2,
  Volume2,
} from 'lucide-react'
import { CaptionItem } from '@/components/CaptionItem'
import { CompareSessionsModal } from '@/components/CompareSessionsModal'
import { SessionIntelligenceTabs } from '@/components/SessionIntelligenceTabs'
import { useToast } from '@/components/Toast'
import { apiRequest, getStoredToken } from '@/services/api'
import type { MeetingSummary, SpeakerProfile, SpeechSession, TranscriptSegment } from '@/types'

interface HistoryProps {
  initialSessionId?: string | null
}

export const HistoryPage: React.FC<HistoryProps> = ({ initialSessionId }) => {
  const { notify } = useToast()
  const [sessions, setSessions] = useState<SpeechSession[]>([])
  const [searchQ, setSearchQ] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(initialSessionId || null)
  const [detail, setDetail] = useState<{
    session: SpeechSession
    segments: TranscriptSegment[]
    speakers: SpeakerProfile[]
    summary: MeetingSummary | null
  } | null>(null)
  const [loadingList, setLoadingList] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [renamingTitle, setRenamingTitle] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')
  const [busyAI, setBusyAI] = useState(false)
  const [spkKey, setSpkKey] = useState('Speaker 1')
  const [spkName, setSpkName] = useState('')
  const [compareOpen, setCompareOpen] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)

  const fetchSessions = async (q = '') => {
    setLoadingList(true)
    try {
      const res = await apiRequest<{ sessions: SpeechSession[] }>(
        `/api/sessions${q ? `?q=${encodeURIComponent(q)}` : ''}`
      )
      setSessions(res.sessions)
      if (!selectedId && res.sessions.length > 0) {
        setSelectedId(res.sessions[0].id)
      }
    } finally {
      setLoadingList(false)
    }
  }

  const fetchDetail = async (id: string) => {
    setLoadingDetail(true)
    try {
      const res = await apiRequest<{
        session: SpeechSession
        segments: TranscriptSegment[]
        speakers: SpeakerProfile[]
        summary: MeetingSummary | null
      }>(`/api/sessions/${id}`)
      setDetail(res)
      setTitleDraft(res.session.title)
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load session', 'error')
    } finally {
      setLoadingDetail(false)
    }
  }

  useEffect(() => {
    void fetchSessions()
  }, [])

  useEffect(() => {
    if (initialSessionId) setSelectedId(initialSessionId)
  }, [initialSessionId])

  useEffect(() => {
    if (selectedId) {
      void fetchDetail(selectedId)
    }
  }, [selectedId])

  const handleDelete = async (id: string) => {
    await apiRequest(`/api/sessions/${id}`, { method: 'DELETE' })
    notify('Session deleted', 'info')
    setDetail(null)
    setSelectedId(null)
    void fetchSessions(searchQ)
  }

  const handleRenameTitle = async () => {
    if (!detail || !titleDraft.trim()) return
    await apiRequest(`/api/sessions/${detail.session.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ title: titleDraft.trim() }),
    })
    setRenamingTitle(false)
    notify('Session renamed', 'success')
    void fetchSessions(searchQ)
    void fetchDetail(detail.session.id)
  }

  const handleGenerateSummary = async () => {
    if (!detail) return
    setBusyAI(true)
    try {
      const res = await apiRequest<{ summary: MeetingSummary }>(
        `/api/sessions/${detail.session.id}/summary`,
        { method: 'POST' }
      )
      setDetail({ ...detail, summary: res.summary })
      notify('Meeting summary generated', 'success')
    } finally {
      setBusyAI(false)
    }
  }

  const handleExtractActions = async () => {
    if (!detail) return
    setBusyAI(true)
    try {
      const res = await apiRequest<{ extracted_count: number }>(
        `/api/sessions/${detail.session.id}/actions/extract`,
        { method: 'POST' }
      )
      notify(`Extracted ${res.extracted_count} new action item(s)`, 'success')
    } finally {
      setBusyAI(false)
    }
  }

  const handleExport = async (fmt: string) => {
    if (!detail) return
    const token = getStoredToken()
    const res = await fetch(`/api/sessions/${detail.session.id}/export?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${detail.session.title.replace(/\W+/g, '_')}.${fmt}`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleEditSegment = async (
    segId: string,
    newText: string,
    speakerLabel?: string,
    meta?: { language?: string; optInDataset?: boolean }
  ) => {
    if (!detail) return
    const res = await apiRequest<{ segment: TranscriptSegment }>(
      `/api/sessions/${detail.session.id}/segments/${segId}`,
      {
        method: 'PATCH',
        body: JSON.stringify({
          text: newText,
          speaker_label: speakerLabel,
          language: meta?.language,
          opt_in_dataset: Boolean(meta?.optInDataset),
        }),
      }
    )
    setDetail({
      ...detail,
      segments: detail.segments.map((s) => (s.id === segId ? res.segment : s)),
    })
    notify('Transcript segment & revision saved', 'success')
  }

  const handleRenameSpeaker = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!detail || !spkName.trim()) return
    await apiRequest(`/api/sessions/${detail.session.id}/speakers`, {
      method: 'POST',
      body: JSON.stringify({ speaker_key: spkKey, display_name: spkName.trim() }),
    })
    notify(`Renamed ${spkKey} to ${spkName.trim()}`, 'success')
    setSpkName('')
    await fetchDetail(detail.session.id)
  }

  const jumpAudio = (timeSec: number) => {
    if (audioRef.current) {
      audioRef.current.currentTime = timeSec
      void audioRef.current.play()
    }
  }

  const speakerColorMap: Record<string, string> = {}
  detail?.speakers.forEach((sp) => {
    speakerColorMap[sp.display_name] = sp.color_hex
    speakerColorMap[sp.speaker_key] = sp.color_hex
  })

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Session History & Exports</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Review timestamped transcripts, study packs, decisions, revisions, or compare sessions.
          </p>
        </div>
        {sessions.length >= 2 && (
          <button
            type="button"
            onClick={() => setCompareOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-violet-500/50 px-3.5 py-2 text-xs font-semibold"
          >
            <ArrowLeftRight className="h-4 w-4 text-violet-400" /> Compare Sessions
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Session list sidebar */}
        <section className="lg:col-span-4 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 h-[72vh] flex flex-col">
          <div className="relative">
            <Search className="h-4 w-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]" />
            <input
              type="text"
              value={searchQ}
              onChange={(e) => {
                setSearchQ(e.target.value)
                void fetchSessions(e.target.value)
              }}
              placeholder="Search sessions..."
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] pl-9 pr-3 py-2 text-xs"
            />
          </div>

          <div className="flex-1 overflow-y-auto space-y-2">
            {loadingList ? (
              <div className="space-y-2">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="h-16 rounded-xl bg-[var(--bg-elevated)] animate-pulse" />
                ))}
              </div>
            ) : sessions.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)] text-center py-8">
                No matching sessions found.
              </p>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedId(s.id)}
                  className={`w-full text-left rounded-xl border p-3 transition ${
                    selectedId === s.id
                      ? 'border-violet-500 bg-violet-500/10'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-app)] hover:bg-[var(--bg-elevated)]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold truncate">{s.title}</span>
                    {s.is_demo && (
                      <span className="shrink-0 rounded bg-cyan-500/15 px-1.5 py-0.5 text-[9px] font-bold text-cyan-400">
                        DEMO
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] mt-1 font-mono">
                    {s.duration_sec}s · {s.inference_mode} · {s.status}
                  </p>
                </button>
              ))
            )}
          </div>
        </section>

        {/* Session detail */}
        <section className="lg:col-span-8 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4 h-[72vh] overflow-y-auto">
          {loadingDetail ? (
            <div className="h-40 rounded-xl bg-[var(--bg-elevated)] animate-pulse" />
          ) : !detail ? (
            <div className="h-full flex flex-col items-center justify-center text-sm text-[var(--text-secondary)]">
              <FileText className="h-8 w-8 mb-2 opacity-50" />
              Select a session to inspect its transcript, summary, and exports.
            </div>
          ) : (
            <>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[var(--border-subtle)]">
                <div className="flex items-center gap-2 min-w-0">
                  {renamingTitle ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={titleDraft}
                        onChange={(e) => setTitleDraft(e.target.value)}
                        className="rounded-lg border border-violet-500 bg-[var(--bg-app)] px-2.5 py-1 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => void handleRenameTitle()}
                        className="rounded-lg bg-violet-600 px-3 py-1 text-xs text-white"
                      >
                        Save
                      </button>
                    </div>
                  ) : (
                    <>
                      <h2 className="text-lg font-bold truncate">{detail.session.title}</h2>
                      <button
                        type="button"
                        onClick={() => setRenamingTitle(true)}
                        aria-label="Rename session"
                        className="p-1 text-[var(--text-secondary)] hover:text-violet-400"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                    </>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={busyAI}
                    onClick={() => void handleGenerateSummary()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-medium text-white"
                  >
                    <Sparkles className="h-3.5 w-3.5" /> Summarize
                  </button>
                  <button
                    type="button"
                    disabled={busyAI}
                    onClick={() => void handleExtractActions()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium"
                  >
                    <CheckSquare className="h-3.5 w-3.5 text-emerald-400" /> Extract Actions
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(detail.session.id)}
                    aria-label="Delete session"
                    className="p-1.5 rounded-lg border border-rose-500/30 text-rose-400 hover:bg-rose-500/10"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {/* Export Bar + Speaker Rename */}
              <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 text-[var(--text-secondary)] mr-1">
                    <Download className="h-3.5 w-3.5" /> Export:
                  </span>
                  {(['txt', 'csv', 'json', 'pdf', 'srt', 'vtt'] as const).map((fmt) => (
                    <button
                      key={fmt}
                      type="button"
                      onClick={() => void handleExport(fmt)}
                      className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] hover:border-violet-500 px-2.5 py-1 font-mono uppercase text-[11px]"
                    >
                      {fmt}
                    </button>
                  ))}
                </div>

                <form onSubmit={(e) => void handleRenameSpeaker(e)} className="flex items-center gap-1.5">
                  <select
                    value={spkKey}
                    onChange={(e) => setSpkKey(e.target.value)}
                    aria-label="Speaker label to rename"
                    className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-1"
                  >
                    {['Speaker 1', 'Speaker 2', 'Speaker 3', 'Speaker 4'].map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={spkName}
                    onChange={(e) => setSpkName(e.target.value)}
                    placeholder="Assign name..."
                    className="w-28 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-1"
                  />
                  <button
                    type="submit"
                    className="rounded-lg bg-violet-600 px-2.5 py-1 font-medium text-white"
                  >
                    Rename
                  </button>
                </form>
              </div>

              {/* Consented Audio Player */}
              {detail.session.has_recording && (
                <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3 flex items-center gap-3">
                  <Volume2 className="h-4 w-4 text-violet-400 shrink-0" />
                  <audio
                    ref={audioRef}
                    controls
                    src={`/api/sessions/${detail.session.id}/recording?token=${encodeURIComponent(getStoredToken() || '')}`}
                    className="w-full h-8"
                  />
                </div>
              )}

              {/* Summary Card */}
              {detail.summary && (
                <div className="rounded-xl border border-violet-500/30 bg-violet-500/5 p-4 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold text-sm text-violet-300">Structured Meeting Summary</h3>
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">
                      {detail.summary.generator_type}
                    </span>
                  </div>
                  <p className="leading-relaxed">{detail.summary.overview}</p>
                  {detail.summary.decisions?.length > 0 && (
                    <div>
                      <span className="font-semibold text-emerald-400">Decisions:</span>
                      <ul className="list-disc pl-5 mt-1 space-y-0.5">
                        {detail.summary.decisions.map((d, i) => (
                          <li key={i}>
                            [{d.timestamp_label || '00:00'}] {d.text}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {detail.summary.follow_ups?.length > 0 && (
                    <div>
                      <span className="font-semibold text-cyan-400">Follow-ups:</span>
                      <ul className="list-disc pl-5 mt-1 space-y-0.5">
                        {detail.summary.follow_ups.map((f, i) => (
                          <li key={i}>
                            [{f.timestamp_label || '00:00'}] {f.text}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {/* Phase C Intelligence Tabs: Timeline, Bookmarks, Decisions, Workspace, Study Mode, Revisions */}
              <SessionIntelligenceTabs
                session={detail.session}
                segments={detail.segments}
                onJumpAudio={detail.session.has_recording ? jumpAudio : undefined}
                onRefreshSession={() => void fetchDetail(detail.session.id)}
              />

              {/* Transcript Segments */}
              <div className="space-y-3">
                {detail.segments.map((seg) => (
                  <CaptionItem
                    key={seg.id}
                    segment={seg}
                    speakerColorMap={speakerColorMap}
                    onEdit={handleEditSegment}
                    onJumpAudio={detail.session.has_recording ? jumpAudio : undefined}
                  />
                ))}
              </div>
            </>
          )}
        </section>
      </div>

      <CompareSessionsModal
        open={compareOpen}
        sessions={sessions}
        onClose={() => setCompareOpen(false)}
      />
    </div>
  )
}
