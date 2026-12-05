import React, { useEffect, useState } from 'react'
import { Cpu, Download, Lock, Shield, Trash2, User as UserIcon } from 'lucide-react'
import { apiRequest, getStoredToken } from '@/services/api'
import { useAuth } from '@/stores/AuthContext'
import { useToast } from '@/components/Toast'
import type { HardwareProfile } from '@/types'

export const SettingsPage: React.FC = () => {
  const { user, refreshUser, theme, setTheme, reducedMotion, setReducedMotion, largeText, setLargeText } = useAuth()
  const { notify } = useToast()

  const [fullName, setFullName] = useState(user?.full_name || '')
  const [prefLang, setPrefLang] = useState(user?.preferred_language || 'en')
  const [defaultMode, setDefaultMode] = useState(user?.default_mode || 'balanced')

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')

  const [offlineOnly, setOfflineOnly] = useState(true)
  const [recDefault, setRecDefault] = useState(false)
  const [retentionDays, setRetentionDays] = useState(30)
  const [hwInfo, setHwInfo] = useState<{
    hardware: HardwareProfile
    speech_engine: { backend: string; model: string; compute_type: string }
    recommendation?: { recommended_model: string; tradeoff_summary: string }
  } | null>(null)
  const [calResult, setCalResult] = useState<{
    calibration: { inference_ms: number; measured_rtf: number; backend_used: string; model_used: string }
    recommendation: { recommended_model: string; recommended_mode: string; tradeoff_summary: string }
  } | null>(null)
  const [calibrating, setCalibrating] = useState(false)

  useEffect(() => {
    void apiRequest<{
      offline_only: boolean
      recording_enabled_by_default: boolean
      retention_days: number
    }>('/api/privacy').then((p) => {
      setOfflineOnly(p.offline_only)
      setRecDefault(p.recording_enabled_by_default)
      setRetentionDays(p.retention_days)
    }).catch(() => {
      // keep safe defaults when offline
    })
    void apiRequest<NonNullable<typeof hwInfo>>('/api/system/hardware')
      .then(setHwInfo)
      .catch(() => {})
  }, [])

  const runCalibration = async () => {
    setCalibrating(true)
    try {
      const res = await apiRequest<NonNullable<typeof calResult>>('/api/system/calibrate', {
        method: 'POST',
      })
      setCalResult(res)
      notify(`Hardware calibration done (${res.calibration.measured_rtf}x RTF)`, 'success')
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Calibration failed', 'error')
    } finally {
      setCalibrating(false)
    }
  }

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault()
    await apiRequest('/api/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify({
        full_name: fullName,
        preferred_language: prefLang,
        preferred_theme: theme,
        default_mode: defaultMode,
      }),
    })
    await refreshUser()
    notify('Profile preferences saved', 'success')
  }

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      await apiRequest('/api/auth/password', {
        method: 'POST',
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      })
      setCurrentPassword('')
      setNewPassword('')
      notify('Password updated', 'success')
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Password update failed', 'error')
    }
  }

  const savePrivacy = async () => {
    await apiRequest('/api/privacy', {
      method: 'PATCH',
      body: JSON.stringify({
        offline_only: offlineOnly,
        recording_enabled_by_default: recDefault,
        retention_days: retentionDays,
      }),
    })
    notify('Privacy & retention settings saved', 'success')
  }

  const exportAllBeforeDelete = async () => {
    const res = await fetch('/api/privacy/export-all', {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    })
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'speakify_full_archive.json'
    a.click()
    URL.revokeObjectURL(url)
    notify('Exported complete local archive', 'success')
  }

  const deleteAllSessions = async () => {
    if (!window.confirm('Delete ALL local sessions and recordings for your account? This cannot be undone.')) {
      return
    }
    const res = await apiRequest<{ deleted_sessions: number }>('/api/privacy/all-sessions', {
      method: 'DELETE',
    })
    notify(`Deleted ${res.deleted_sessions} local session(s)`, 'info')
  }

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Settings & Privacy Controls</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Manage your local Speakify account, offline privacy guarantees, retention schedule, and theme.
        </p>
      </div>

      {/* Account Profile */}
      <form
        onSubmit={(e) => void saveProfile(e)}
        className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
      >
        <div className="flex items-center gap-2">
          <UserIcon className="h-5 w-5 text-violet-400" />
          <h2 className="font-semibold text-base">Account & Defaults</h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Full Name</label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Email / Username</label>
            <input
              type="text"
              disabled
              value={`${user?.email} (@${user?.username})`}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 opacity-70"
            />
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Default Language</label>
            <select
              value={prefLang}
              onChange={(e) => setPrefLang(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="en">English (Default)</option>
              <option value="te">Telugu (తెలుగు)</option>
              <option value="hi">Hindi (हिन्दी)</option>
              <option value="ta">Tamil (தமிழ்)</option>
              <option value="auto">Multilingual / Auto</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Default Inference Mode</label>
            <select
              value={defaultMode}
              onChange={(e) => setDefaultMode(e.target.value as typeof defaultMode)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="balanced">Balanced (Hybrid Adaptive)</option>
              <option value="fast">Fast (Low Latency)</option>
              <option value="precision">Precision (High Accuracy)</option>
              <option value="high_accuracy_recording">High Accuracy Recording</option>
              <option value="fixed">Fixed 2.0s Baseline</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="text-[var(--text-secondary)]">Theme:</span>
            {(['dark', 'light', 'high-contrast'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTheme(t)}
                className={`rounded-lg px-2.5 py-1 capitalize border ${
                  theme === t ? 'border-violet-500 bg-violet-600 text-white' : 'border-[var(--border-subtle)]'
                }`}
              >
                {t}
              </button>
            ))}
            <label className="inline-flex items-center gap-1.5 cursor-pointer ml-2">
              <input
                type="checkbox"
                checked={reducedMotion}
                onChange={(e) => setReducedMotion(e.target.checked)}
                className="accent-violet-600"
              />
              <span>Reduced Motion</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={largeText}
                onChange={(e) => setLargeText(e.target.checked)}
                className="accent-violet-600"
              />
              <span>Large Text</span>
            </label>
          </div>
          <button
            type="submit"
            className="rounded-xl bg-violet-600 hover:bg-violet-500 px-4 py-2 text-xs font-semibold text-white"
          >
            Save Profile
          </button>
        </div>
      </form>

      {/* Change Password */}
      <form
        onSubmit={(e) => void changePassword(e)}
        className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3"
      >
        <div className="flex items-center gap-2">
          <Lock className="h-5 w-5 text-cyan-400" />
          <h2 className="font-semibold text-base">Security & Password</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <input
            type="password"
            required
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            placeholder="Current password"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          />
          <input
            type="password"
            required
            minLength={8}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="New password (min 8 chars)"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          />
          <button
            type="submit"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] hover:border-violet-500 px-4 py-2 font-semibold"
          >
            Update Password
          </button>
        </div>
      </form>

      {/* Offline Privacy Mode */}
      <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Shield className="h-5 w-5 text-emerald-400" />
          <h2 className="font-semibold text-base">Offline Privacy Mode & Retention</h2>
        </div>
        <div className="space-y-2.5 text-xs">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={offlineOnly}
              onChange={(e) => setOfflineOnly(e.target.checked)}
              className="accent-violet-600"
            />
            <span>Enforce 100% local-first processing (no external cloud inference requests)</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={recDefault}
              onChange={(e) => setRecDefault(e.target.checked)}
              className="accent-violet-600"
            />
            <span>Save audio recordings by default (keep unchecked for transcript-only privacy)</span>
          </label>
          <div className="flex items-center gap-3 pt-1">
            <span className="text-[var(--text-secondary)]">Transcript retention period (days):</span>
            <input
              type="number"
              min={1}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="w-24 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-1.5"
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void savePrivacy()}
              className="rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white"
            >
              Save Privacy Policy
            </button>
            <button
              type="button"
              onClick={() => void exportAllBeforeDelete()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] hover:border-violet-500 px-4 py-2 text-xs font-semibold"
            >
              <Download className="h-3.5 w-3.5" /> Export All Data (JSON)
            </button>
          </div>
          <button
            type="button"
            onClick={() => void deleteAllSessions()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 hover:bg-rose-500/20 px-4 py-2 text-xs font-semibold text-rose-300"
          >
            <Trash2 className="h-3.5 w-3.5" /> Delete All Local Session Data
          </button>
        </div>
      </section>

      {/* Active Hardware & Inference Engine */}
      {hwInfo && (
        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="h-5 w-5 text-violet-400" />
              <h2 className="font-semibold text-base">Active Hardware &amp; Speech Backend</h2>
            </div>
            <button
              type="button"
              disabled={calibrating}
              onClick={() => void runCalibration()}
              className="rounded-xl border border-violet-500/40 bg-violet-500/10 hover:bg-violet-500/20 px-3 py-1.5 font-semibold text-violet-300"
            >
              {calibrating ? 'Calibrating...' : 'Run Host Calibration'}
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 font-mono text-[11px] rounded-xl bg-[var(--bg-app)] p-3 border border-[var(--border-subtle)]">
            <div>OS / CPU: {hwInfo.hardware.os_name} · {hwInfo.hardware.cpu_brand}</div>
            <div>GPU: {hwInfo.hardware.gpu_vendor || 'CPU'} ({hwInfo.hardware.gpu_name || 'Standard'})</div>
            <div>Active Engine: {hwInfo.speech_engine.backend} ({hwInfo.speech_engine.model}, {hwInfo.speech_engine.compute_type})</div>
            <div>Available Backends: {(hwInfo.hardware.available_backends || []).join(', ')}</div>
          </div>
          {hwInfo.recommendation && (
            <p className="text-[var(--text-secondary)]">{hwInfo.recommendation.tradeoff_summary}</p>
          )}
          {calResult && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3 font-mono text-[11px]">
              Measured RTF: {calResult.calibration.measured_rtf}x ({calResult.calibration.inference_ms}ms for 1.5s) ·{' '}
              Recommended Mode: {calResult.recommendation.recommended_mode} · Model: {calResult.recommendation.recommended_model}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
