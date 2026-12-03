import React, { useMemo, useState } from 'react'
import { Eye, EyeOff, Lock, ShieldCheck, Sparkles, Sun, Moon, Contrast, Globe2 } from 'lucide-react'
import { SpeakifyLogo } from '@/components/SpeakifyLogo'
import { useAuth } from '@/stores/AuthContext'
import { useToast } from '@/components/Toast'

export const AuthPage: React.FC = () => {
  const { login, signup, theme, setTheme } = useAuth()
  const { notify } = useToast()
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showPass, setShowPass] = useState(false)

  // Login fields
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')

  // Signup fields
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState('en')

  const passwordStrength = useMemo(() => {
    if (!password) return { score: 0, label: 'Empty', color: 'bg-slate-700' }
    let score = 0
    if (password.length >= 8) score++
    if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score++
    if (/\d/.test(password)) score++
    if (/[^A-Za-z0-9]/.test(password)) score++
    if (score <= 1) return { score: 1, label: 'Weak', color: 'bg-rose-500' }
    if (score === 2) return { score: 2, label: 'Fair', color: 'bg-amber-500' }
    if (score === 3) return { score: 3, label: 'Good', color: 'bg-cyan-500' }
    return { score: 4, label: 'Strong', color: 'bg-emerald-500' }
  }, [password])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      if (mode === 'login') {
        await login(identifier, password)
        notify('Welcome back to Speakify', 'success')
      } else {
        if (password !== confirmPassword) {
          throw new Error('Passwords do not match')
        }
        await signup({
          email,
          username,
          full_name: fullName,
          password,
          preferred_language: preferredLanguage,
        })
        notify('Account created! All data stays 100% local on your machine.', 'success')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen flex flex-col justify-between bg-[var(--bg-app)] text-[var(--text-primary)] px-4 py-6 sm:px-8">
      <header className="max-w-6xl w-full mx-auto flex items-center justify-between">
        <SpeakifyLogo size={40} showWordmark showTagline />
        <div className="flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1">
          <button
            type="button"
            onClick={() => setTheme('dark')}
            aria-label="Dark theme"
            className={`p-2 rounded-lg text-xs transition ${theme === 'dark' ? 'bg-violet-600 text-white' : 'text-slate-400 hover:text-white'}`}
          >
            <Moon className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setTheme('light')}
            aria-label="Light theme"
            className={`p-2 rounded-lg text-xs transition ${theme === 'light' ? 'bg-violet-600 text-white' : 'text-slate-400 hover:text-slate-900'}`}
          >
            <Sun className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setTheme('high-contrast')}
            aria-label="High contrast theme"
            className={`p-2 rounded-lg text-xs transition ${theme === 'high-contrast' ? 'bg-violet-600 text-white' : 'text-slate-400 hover:text-white'}`}
          >
            <Contrast className="h-4 w-4" />
          </button>
        </div>
      </header>

      <main className="max-w-5xl w-full mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 items-center my-8">
        {/* Value proposition column */}
        <section className="lg:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-violet-500/30 bg-violet-500/10 px-3.5 py-1.5 text-xs font-medium text-violet-400">
            <ShieldCheck className="h-4 w-4" />
            Privacy-First Local Speech Intelligence
          </div>
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight leading-tight">
            Every Voice. Every Language.{' '}
            <span className="text-violet-400">Understood.</span>
          </h1>
          <p className="text-sm sm:text-base text-[var(--text-secondary)] leading-relaxed max-w-xl">
            Real-time multilingual & Telugu–English code-switched live captions, adaptive
            noise-aware inference, speaker diarization, live rooms, and local RAG conversation
            intelligence — running directly on your hardware with zero paid cloud APIs.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
            {[
              {
                icon: Sparkles,
                title: 'Adaptive Inference Engine',
                desc: 'Dynamic audio segmentation & selective low-confidence reprocessing.',
              },
              {
                icon: Globe2,
                title: 'Telugu–English Code-Switching',
                desc: 'Preserves Telugu, Hindi, Tamil & English scripts without silent translation.',
              },
              {
                icon: Lock,
                title: 'Zero Mandatory Cloud',
                desc: 'Local SQLite workspace, explicit mic consent, and recordings off by default.',
              },
              {
                icon: ShieldCheck,
                title: 'WCAG 2.2 AA Accessibility',
                desc: 'Full-screen caption stage, font scaling, high contrast & keyboard controls.',
              },
            ].map((item) => (
              <div
                key={item.title}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
              >
                <item.icon className="h-4 w-4 text-violet-400 mb-2" />
                <h2 className="text-sm font-semibold">{item.title}</h2>
                <p className="text-xs text-[var(--text-secondary)] mt-1 leading-relaxed">
                  {item.desc}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Auth card */}
        <section className="lg:col-span-6">
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 sm:p-8 shadow-2xl">
            <div className="grid grid-cols-2 gap-2 rounded-xl bg-[var(--bg-elevated)] p-1 mb-6">
              <button
                type="button"
                onClick={() => {
                  setMode('login')
                  setError(null)
                }}
                className={`py-2.5 text-sm font-semibold rounded-lg transition ${
                  mode === 'login'
                    ? 'bg-violet-600 text-white shadow'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('signup')
                  setError(null)
                }}
                className={`py-2.5 text-sm font-semibold rounded-lg transition ${
                  mode === 'signup'
                    ? 'bg-violet-600 text-white shadow'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                Create Account
              </button>
            </div>

            {error && (
              <div
                role="alert"
                className="mb-4 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-300"
              >
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === 'signup' && (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="full-name" className="block text-xs font-medium mb-1.5">
                        Full Name
                      </label>
                      <input
                        id="full-name"
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Tejas Kumar"
                        className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label htmlFor="username" className="block text-xs font-medium mb-1.5">
                        Username
                      </label>
                      <input
                        id="username"
                        type="text"
                        required
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="tejas_k"
                        className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="email" className="block text-xs font-medium mb-1.5">
                      Email Address
                    </label>
                    <input
                      id="email"
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="tejas@university.edu"
                      className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label htmlFor="pref-lang" className="block text-xs font-medium mb-1.5">
                      Primary Speech Language Preference
                    </label>
                    <select
                      id="pref-lang"
                      value={preferredLanguage}
                      onChange={(e) => setPreferredLanguage(e.target.value)}
                      className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                    >
                      <option value="en">English (Recommended Default)</option>
                      <option value="te">Telugu (తెలుగు)</option>
                      <option value="hi">Hindi (हिन्दी)</option>
                      <option value="ta">Tamil (தமிழ்)</option>
                      <option value="auto">Multilingual (English + Telugu)</option>
                    </select>
                  </div>
                </>
              )}

              {mode === 'login' && (
                <div>
                  <label htmlFor="identifier" className="block text-xs font-medium mb-1.5">
                    Email or Username
                  </label>
                  <input
                    id="identifier"
                    type="text"
                    required
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    placeholder="you@domain.com or username"
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                  />
                </div>
              )}

              <div>
                <label htmlFor="password" className="block text-xs font-medium mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    type={showPass ? 'text' : 'password'}
                    required
                    minLength={mode === 'signup' ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === 'signup' ? 'At least 8 characters' : 'Enter password'}
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 pr-10 text-sm focus:border-violet-500 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPass((v) => !v)}
                    aria-label={showPass ? 'Hide secret input' : 'Reveal secret input'}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                  >
                    {showPass ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {mode === 'signup' && password.length > 0 && (
                  <div className="mt-2 flex items-center gap-2">
                    <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className={`h-full transition-all ${passwordStrength.color}`}
                        style={{ width: `${(passwordStrength.score / 4) * 100}%` }}
                      />
                    </div>
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      {passwordStrength.label}
                    </span>
                  </div>
                )}
              </div>

              {mode === 'signup' && (
                <div>
                  <label htmlFor="confirm-password" className="block text-xs font-medium mb-1.5">
                    Confirm Password
                  </label>
                  <input
                    id="confirm-password"
                    type={showPass ? 'text' : 'password'}
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter password"
                    className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm focus:border-violet-500 focus:outline-none"
                  />
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-60 px-4 py-2.5 text-sm font-semibold text-white transition shadow-lg shadow-violet-600/20"
              >
                {busy
                  ? 'Please wait...'
                  : mode === 'login'
                    ? 'Sign In to Workspace'
                    : 'Create Local Account'}
              </button>
            </form>

            <p className="mt-5 text-[11px] text-center text-[var(--text-secondary)] leading-relaxed">
              Passwords are salted &amp; hashed with bcrypt in a local SQLite workspace (files stay on
              disk without transparent DB encryption unless host disk encryption is enabled).
              Microphone capture &amp; recording always require explicit consent.
            </p>
          </div>
        </section>
      </main>

      <footer className="max-w-6xl w-full mx-auto text-center text-xs text-[var(--text-secondary)]">
        Speakify v1.0 · Open-Source Local Multilingual Speech Intelligence
      </footer>
    </div>
  )
}
