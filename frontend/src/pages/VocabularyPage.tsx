import React, { useEffect, useState } from 'react'
import { BookOpen, Plus, Trash2 } from 'lucide-react'
import { apiRequest } from '@/services/api'
import { useToast } from '@/components/Toast'
import type { VocabularyTerm } from '@/types'

export const VocabularyPage: React.FC = () => {
  const { notify } = useToast()
  const [terms, setTerms] = useState<VocabularyTerm[]>([])
  const [term, setTerm] = useState('')
  const [category, setCategory] = useState<VocabularyTerm['category']>('technical')
  const [language, setLanguage] = useState('en')
  const [phoneticHint, setPhoneticHint] = useState('')

  const load = async () => {
    const res = await apiRequest<{ terms: VocabularyTerm[] }>('/api/vocabulary')
    setTerms(res.terms)
  }

  useEffect(() => {
    void load()
  }, [])

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!term.trim()) return
    await apiRequest('/api/vocabulary', {
      method: 'POST',
      body: JSON.stringify({
        term: term.trim(),
        category,
        language,
        phonetic_hint: phoneticHint.trim() || null,
      }),
    })
    setTerm('')
    setPhoneticHint('')
    notify('Added custom term to Whisper prompt context', 'success')
    void load()
  }

  const handleDelete = async (id: string) => {
    await apiRequest(`/api/vocabulary/${id}`, { method: 'DELETE' })
    setTerms((prev) => prev.filter((t) => t.id !== id))
  }

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Personalized Vocabulary Engine</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Add participant names, college names, project acronyms, and Telugu/regional phrases. Injected into ASR initial prompting during live & file transcription.
        </p>
      </div>

      <form
        onSubmit={handleAdd}
        className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs"
      >
        <input
          type="text"
          required
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          placeholder="Term (e.g. Speakify, JNTU, గురువారం)"
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
        />
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value as VocabularyTerm['category'])}
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
        >
          <option value="participant">Participant Name</option>
          <option value="college">College / Institution</option>
          <option value="project">Project Name</option>
          <option value="technical">Technical Term</option>
          <option value="regional">Regional Word</option>
          <option value="phrase">Frequent Phrase</option>
        </select>
        <select
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
        >
          <option value="en">English</option>
          <option value="te">Telugu</option>
          <option value="hi">Hindi</option>
          <option value="ta">Tamil</option>
        </select>
        <button
          type="submit"
          className="rounded-xl bg-violet-600 hover:bg-violet-500 px-4 py-2 font-semibold text-white inline-flex items-center justify-center gap-1.5"
        >
          <Plus className="h-4 w-4" /> Add Term
        </button>
      </form>

      <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
        {terms.length === 0 ? (
          <div className="text-center py-10 text-sm text-[var(--text-secondary)]">
            <BookOpen className="h-7 w-7 mx-auto mb-2 opacity-60" />
            No custom vocabulary terms yet. Add names or domain jargon above.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {terms.map((t) => (
              <div
                key={t.id}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <p className="text-sm font-semibold truncate">{t.term}</p>
                  <p className="text-[11px] text-[var(--text-secondary)] font-mono">
                    {t.category} · {t.language}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDelete(t.id)}
                  aria-label={`Remove ${t.term}`}
                  className="p-1.5 text-[var(--text-secondary)] hover:text-rose-400"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
