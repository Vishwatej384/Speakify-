import React, { useEffect, useState } from 'react'
import { Bot, Search, Send, Sparkles } from 'lucide-react'
import { apiRequest } from '@/services/api'
import { useToast } from '@/components/Toast'
import type { SpeechSession } from '@/types'

interface Citation {
  segment_id: string
  session_id: string
  session_title: string
  speaker_label: string
  start_time: number
  language: string
  text: string
  score: number
}

interface SearchHit {
  id: string
  session_id: string
  session_title: string
  speaker_label: string
  start_time: number
  language: string
  text: string
  score?: number
}

export const ConversationAIPage: React.FC = () => {
  const { notify } = useToast()
  const [sessions, setSessions] = useState<SpeechSession[]>([])
  const [sessionId, setSessionId] = useState('')
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [chatHistory, setChatHistory] = useState<
    Array<{
      q: string
      answer: string
      backend: string
      embedder: string
      citations: Citation[]
    }>
  >([])

  // Intelligent search state
  const [searchQ, setSearchQ] = useState('')
  const [searchMode, setSearchMode] = useState<'hybrid' | 'keyword' | 'semantic'>('hybrid')
  const [speakerFilter, setSpeakerFilter] = useState('')
  const [langFilter, setLangFilter] = useState('all')
  const [searchResults, setSearchResults] = useState<SearchHit[]>([])

  useEffect(() => {
    void apiRequest<{ sessions: SpeechSession[] }>('/api/sessions').then((r) => setSessions(r.sessions))
  }, [])

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!question.trim()) return
    setAsking(true)
    const qText = question.trim()
    setQuestion('')
    try {
      const res = await apiRequest<{
        answer: string
        generator_backend: string
        embedding_backend: string
        citations: Citation[]
      }>('/api/chat', {
        method: 'POST',
        body: JSON.stringify({
          question: qText,
          session_id: sessionId || null,
        }),
      })
      setChatHistory((prev) => [
        ...prev,
        {
          q: qText,
          answer: res.answer,
          backend: res.generator_backend,
          embedder: res.embedding_backend,
          citations: res.citations,
        },
      ])
    } catch (err) {
      notify(err instanceof Error ? err.message : 'RAG query failed', 'error')
    } finally {
      setAsking(false)
    }
  }

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    const params = new URLSearchParams()
    params.set('q', searchQ)
    params.set('mode', searchMode)
    if (speakerFilter.trim()) params.set('speaker', speakerFilter.trim())
    if (langFilter !== 'all') params.set('language', langFilter)
    if (sessionId) params.set('session_id', sessionId)
    try {
      const res = await apiRequest<{ results: SearchHit[] }>(`/api/search?${params.toString()}`)
      setSearchResults(res.results)
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Search failed', 'error')
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Conversation AI & Semantic Search</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Local FAISS + Sentence-Transformer RAG over saved transcripts with timestamp citations and multi-filter search.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* RAG Chat */}
        <section className="lg:col-span-7 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 flex flex-col h-[70vh]">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--border-subtle)]">
            <div className="flex items-center gap-2">
              <Bot className="h-5 w-5 text-violet-400" />
              <h2 className="font-semibold text-sm">Chat With Your Conversations</h2>
            </div>
            <select
              value={sessionId}
              onChange={(e) => setSessionId(e.target.value)}
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-1.5 text-xs max-w-[240px]"
            >
              <option value="">All Saved Sessions</option>
              {sessions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          </div>

          <div className="flex-1 overflow-y-auto py-4 space-y-4">
            {chatHistory.length === 0 ? (
              <div className="space-y-3 text-xs text-[var(--text-secondary)]">
                <p>Ask grounded questions across your meetings:</p>
                <div className="flex flex-wrap gap-2">
                  {[
                    'What decisions were made?',
                    'Who is responsible for the backend?',
                    'What did Priya say about the deadline?',
                    'What tasks are still pending?',
                  ].map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => setQuestion(prompt)}
                      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] hover:border-violet-500 px-3 py-1.5 text-left"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              chatHistory.map((turn, idx) => (
                <div key={idx} className="space-y-2">
                  <div className="rounded-xl bg-violet-600/20 border border-violet-500/30 px-3.5 py-2 text-sm">
                    {turn.q}
                  </div>
                  <div className="rounded-xl bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3.5 space-y-2.5 text-sm">
                    <div className="flex items-center justify-between text-[10px] font-mono text-[var(--text-secondary)]">
                      <span className="inline-flex items-center gap-1 text-cyan-400">
                        <Sparkles className="h-3 w-3" /> {turn.backend}
                      </span>
                      <span>Index: {turn.embedder}</span>
                    </div>
                    <p className="whitespace-pre-line leading-relaxed text-xs sm:text-sm">
                      {turn.answer}
                    </p>
                    {turn.citations.length > 0 && (
                      <div className="border-t border-[var(--border-subtle)] pt-2 space-y-1">
                        <p className="text-[11px] font-semibold text-[var(--text-secondary)]">
                          Supporting Timestamp Citations:
                        </p>
                        {turn.citations.slice(0, 3).map((c) => (
                          <div
                            key={c.segment_id}
                            className="text-[11px] rounded-lg bg-[var(--bg-surface)] px-2.5 py-1.5"
                          >
                            <span className="font-mono text-violet-400">
                              [{Math.floor(c.start_time / 60)}:{String(Math.floor(c.start_time % 60)).padStart(2, '0')}]
                            </span>{' '}
                            <span className="font-semibold">{c.speaker_label}:</span> {c.text}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleAsk} className="pt-3 border-t border-[var(--border-subtle)] flex gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about decisions, assignees, deadlines..."
              className="flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3.5 py-2.5 text-sm"
            />
            <button
              type="submit"
              disabled={asking}
              className="rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 px-4 py-2 text-sm font-semibold text-white inline-flex items-center gap-1.5"
            >
              <Send className="h-4 w-4" /> Ask
            </button>
          </form>
        </section>

        {/* Intelligent Search */}
        <section className="lg:col-span-5 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 flex flex-col h-[70vh] space-y-3">
          <div className="flex items-center gap-2">
            <Search className="h-5 w-5 text-cyan-400" />
            <h2 className="font-semibold text-sm">Intelligent Transcript Search</h2>
          </div>

          <form onSubmit={handleSearch} className="space-y-2.5 text-xs">
            <input
              type="text"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="Keyword or semantic concept (e.g. demo deadline)"
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
            <div className="grid grid-cols-3 gap-2">
              <select
                value={searchMode}
                onChange={(e) => setSearchMode(e.target.value as typeof searchMode)}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-2"
              >
                <option value="hybrid">Hybrid</option>
                <option value="semantic">Semantic</option>
                <option value="keyword">Keyword</option>
              </select>
              <input
                type="text"
                value={speakerFilter}
                onChange={(e) => setSpeakerFilter(e.target.value)}
                placeholder="Speaker filter"
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2"
              />
              <select
                value={langFilter}
                onChange={(e) => setLangFilter(e.target.value)}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-2"
              >
                <option value="all">All Langs</option>
                <option value="en">English</option>
                <option value="te">Telugu</option>
                <option value="hi">Hindi</option>
                <option value="ta">Tamil</option>
              </select>
            </div>
            <button
              type="submit"
              className="w-full rounded-xl bg-cyan-600 hover:bg-cyan-500 py-2 font-semibold text-white"
            >
              Search Transcripts
            </button>
          </form>

          <div className="flex-1 overflow-y-auto space-y-2">
            {searchResults.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)] text-center py-8">
                Run a keyword, semantic, or speaker-filtered search above.
              </p>
            ) : (
              searchResults.map((hit) => (
                <div
                  key={hit.id}
                  className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                    <span className="font-semibold text-violet-400">{hit.speaker_label}</span>
                    <span className="font-mono">
                      {Math.floor(hit.start_time / 60)}:{String(Math.floor(hit.start_time % 60)).padStart(2, '0')} · {hit.language}
                    </span>
                  </div>
                  <p className="leading-relaxed">{hit.text}</p>
                  <p className="text-[10px] text-[var(--text-secondary)] truncate">
                    Session: {hit.session_title}
                  </p>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
