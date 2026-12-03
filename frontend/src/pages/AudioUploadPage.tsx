import React, { useEffect, useState } from 'react'
import { CheckCircle2, FileAudio, Loader2, Upload } from 'lucide-react'
import { apiRequest } from '@/services/api'
import { useToast } from '@/components/Toast'
import type { NavSection } from '@/components/Layout'
import type { SpeechSession } from '@/types'

interface UploadPageProps {
  onNavigate: (section: NavSection, sessionId?: string) => void
}

export const AudioUploadPage: React.FC<UploadPageProps> = ({ onNavigate }) => {
  const { notify } = useToast()
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [language, setLanguage] = useState('auto')
  const [translationTarget, setTranslationTarget] = useState('')
  const [noiseSuppression, setNoiseSuppression] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [job, setJob] = useState<{
    job_id: string
    session_id: string
    status: string
    progress: number
    error: string | null
  } | null>(null)

  useEffect(() => {
    if (!job || job.status === 'completed' || job.status === 'failed') return
    const timer = window.setInterval(async () => {
      try {
        const res = await apiRequest<{ job: typeof job }>(`/api/upload/${job.job_id}`)
        setJob(res.job)
        if (res.job?.status === 'completed') {
          notify('Audio transcription completed with summary & action items!', 'success')
        } else if (res.job?.status === 'failed') {
          notify(res.job.error || 'Audio processing failed', 'error')
        }
      } catch {
        // stop polling on error
      }
    }, 1200)
    return () => window.clearInterval(timer)
  }, [job, notify])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!file) return
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('title', title.trim() || file.name.replace(/\.[^.]+$/, ''))
      form.append('language_mode', language)
      if (translationTarget) form.append('translation_target', translationTarget)
      form.append('noise_suppression', String(noiseSuppression))

      const res = await apiRequest<{
        job: NonNullable<typeof job>
        session: SpeechSession
      }>('/api/upload', {
        method: 'POST',
        body: form,
      })
      setJob(res.job)
      notify('Audio uploaded — background transcription running', 'info')
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Upload failed', 'error')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Audio File Transcription</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Upload recorded classes, interviews, or meetings (WAV, MP3, M4A, OGG, WebM, FLAC up to 100 MB). Processed asynchronously without blocking live microphone sessions.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 space-y-5"
      >
        <label className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-[var(--border-subtle)] hover:border-violet-500/60 bg-[var(--bg-app)] p-8 cursor-pointer transition">
          <Upload className="h-8 w-8 text-violet-400 mb-3" />
          <span className="text-sm font-semibold">
            {file ? file.name : 'Choose an audio file to transcribe'}
          </span>
          <span className="text-xs text-[var(--text-secondary)] mt-1">
            {file ? `${(file.size / (1024 * 1024)).toFixed(2)} MB` : 'Supports WAV, MP3, M4A, OGG, WebM, FLAC'}
          </span>
          <input
            type="file"
            accept=".wav,.mp3,.m4a,.ogg,.webm,.flac,.aac"
            onChange={(e) => {
              const picked = e.target.files?.[0] || null
              setFile(picked)
              if (picked && !title) setTitle(picked.name.replace(/\.[^.]+$/, ''))
            }}
            className="hidden"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Session Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Operating Systems Lecture 4"
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Speech Language</label>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="auto">Auto (Multilingual)</option>
              <option value="en">English</option>
              <option value="te">Telugu (తెలుగు)</option>
              <option value="hi">Hindi (हिन्दी)</option>
              <option value="ta">Tamil (தமிழ்)</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Optional Translation</label>
            <select
              value={translationTarget}
              onChange={(e) => setTranslationTarget(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="">Off</option>
              <option value="en">English</option>
              <option value="te">Telugu</option>
              <option value="hi">Hindi</option>
              <option value="ta">Tamil</option>
            </select>
          </div>
        </div>

        <label className="inline-flex items-center gap-2 text-xs cursor-pointer">
          <input
            type="checkbox"
            checked={noiseSuppression}
            onChange={(e) => setNoiseSuppression(e.target.checked)}
            className="accent-violet-600"
          />
          <span>Apply spectral noise suppression before recognition</span>
        </label>

        <button
          type="submit"
          disabled={!file || uploading}
          className="w-full rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 py-2.5 text-sm font-semibold text-white inline-flex items-center justify-center gap-2"
        >
          <FileAudio className="h-4 w-4" />
          {uploading ? 'Uploading...' : 'Start Background Transcription'}
        </button>
      </form>

      {job && (
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
          <div className="flex items-center justify-between text-sm">
            <span className="font-semibold flex items-center gap-2">
              {job.status === 'completed' ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              ) : (
                <Loader2 className="h-4 w-4 animate-spin text-violet-400" />
              )}
              Status: <span className="uppercase font-mono text-xs">{job.status}</span>
            </span>
            <span className="font-mono text-xs">{job.progress}%</span>
          </div>
          <div className="h-2 rounded-full bg-[var(--bg-app)] overflow-hidden">
            <div
              className="h-full bg-violet-600 transition-all duration-300"
              style={{ width: `${job.progress}%` }}
            />
          </div>
          {job.error && <p className="text-xs text-rose-400">{job.error}</p>}
          {job.status === 'completed' && (
            <button
              type="button"
              onClick={() => onNavigate('history', job.session_id)}
              className="rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white"
            >
              Open Transcript, Summary & Exports
            </button>
          )}
        </div>
      )}
    </div>
  )
}
