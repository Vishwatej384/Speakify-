import React, { useEffect, useState } from 'react'
import { CheckCircle2, Clock, Download, Plus, Trash2 } from 'lucide-react'
import { apiRequest, getStoredToken } from '@/services/api'
import { useToast } from '@/components/Toast'
import type { ActionItem, SpeechSession } from '@/types'

export const ActionItemsPage: React.FC = () => {
  const { notify } = useToast()
  const [items, setItems] = useState<ActionItem[]>([])
  const [sessions, setSessions] = useState<SpeechSession[]>([])
  const [assigneeFilter, setAssigneeFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')

  // New action form
  const [newSessionId, setNewSessionId] = useState('')
  const [newTask, setNewTask] = useState('')
  const [newAssignee, setNewAssignee] = useState('')
  const [newDeadline, setNewDeadline] = useState('')

  const load = async () => {
    const params = new URLSearchParams()
    if (assigneeFilter.trim()) params.set('assignee', assigneeFilter.trim())
    if (statusFilter) params.set('status', statusFilter)
    const [aRes, sRes] = await Promise.all([
      apiRequest<{ action_items: ActionItem[] }>(`/api/actions?${params.toString()}`),
      apiRequest<{ sessions: SpeechSession[] }>('/api/sessions'),
    ])
    setItems(aRes.action_items)
    setSessions(sRes.sessions)
    if (!newSessionId && sRes.sessions.length > 0) setNewSessionId(sRes.sessions[0].id)
  }

  useEffect(() => {
    void load()
  }, [assigneeFilter, statusFilter])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newSessionId || !newTask.trim()) return
    await apiRequest('/api/actions', {
      method: 'POST',
      body: JSON.stringify({
        session_id: newSessionId,
        task: newTask.trim(),
        assignee: newAssignee.trim() || 'Unspecified',
        deadline: newDeadline.trim() || 'Unspecified',
      }),
    })
    setNewTask('')
    setNewAssignee('')
    setNewDeadline('')
    notify('Action item added', 'success')
    void load()
  }

  const updateItem = async (id: string, patch: Partial<ActionItem>) => {
    const res = await apiRequest<{ action_item: ActionItem }>(`/api/actions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
    setItems((prev) => prev.map((a) => (a.id === id ? res.action_item : a)))
  }

  const deleteItem = async (id: string) => {
    await apiRequest(`/api/actions/${id}`, { method: 'DELETE' })
    setItems((prev) => prev.filter((a) => a.id !== id))
    notify('Action item removed', 'info')
  }

  const handleExport = async (fmt: 'csv' | 'json') => {
    const res = await fetch(`/api/actions/export?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    })
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `speakify_action_items.${fmt}`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Action Items</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Extracted tasks, assignees, and deadlines grounded in transcript timestamps. Missing fields stay explicitly Unspecified.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleExport('csv')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium"
          >
            <Download className="h-3.5 w-3.5" /> CSV
          </button>
          <button
            type="button"
            onClick={() => void handleExport('json')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium"
          >
            <Download className="h-3.5 w-3.5" /> JSON
          </button>
        </div>
      </div>

      {/* Add + Filter Bar */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <form
          onSubmit={handleCreate}
          className="lg:col-span-8 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 grid grid-cols-1 sm:grid-cols-4 gap-2.5 text-xs"
        >
          <select
            value={newSessionId}
            onChange={(e) => setNewSessionId(e.target.value)}
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2"
          >
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <input
            type="text"
            required
            value={newTask}
            onChange={(e) => setNewTask(e.target.value)}
            placeholder="Task description..."
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          />
          <input
            type="text"
            value={newAssignee}
            onChange={(e) => setNewAssignee(e.target.value)}
            placeholder="Assignee (or Unspecified)"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          />
          <div className="flex gap-2">
            <input
              type="text"
              value={newDeadline}
              onChange={(e) => setNewDeadline(e.target.value)}
              placeholder="Deadline"
              className="flex-1 min-w-0 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2"
            />
            <button
              type="submit"
              className="rounded-xl bg-violet-600 px-3 py-2 font-semibold text-white inline-flex items-center gap-1"
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </div>
        </form>

        <div className="lg:col-span-4 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex gap-2 text-xs">
          <input
            type="text"
            value={assigneeFilter}
            onChange={(e) => setAssigneeFilter(e.target.value)}
            placeholder="Filter by participant..."
            className="flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2"
          >
            <option value="">All Status</option>
            <option value="pending_confirmation">Pending</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
          </select>
        </div>
      </div>

      {/* Task Cards */}
      {items.length === 0 ? (
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-secondary)]">
          No action items yet. Extract tasks from any session in Session History or add one above.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {items.map((item) => (
            <div
              key={item.id}
              className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="space-y-1 flex-1">
                  <input
                    type="text"
                    defaultValue={item.task}
                    onBlur={(e) => {
                      if (e.target.value.trim() && e.target.value.trim() !== item.task) {
                        void updateItem(item.id, { task: e.target.value.trim() })
                      }
                    }}
                    className={`w-full bg-transparent font-semibold text-sm focus:outline-none ${
                      item.status === 'completed' ? 'line-through opacity-60' : ''
                    }`}
                  />
                  {item.source_quote && (
                    <p className="text-[11px] text-[var(--text-secondary)] italic">
                      [{Math.floor(item.source_timestamp / 60)}:{String(Math.floor(item.source_timestamp % 60)).padStart(2, '0')}] “{item.source_quote}”
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => void deleteItem(item.id)}
                  aria-label="Delete action item"
                  className="p-1 text-[var(--text-secondary)] hover:text-rose-400"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>

              <div className="grid grid-cols-3 gap-2 text-xs">
                <input
                  type="text"
                  defaultValue={item.assignee}
                  aria-label="Assignee"
                  onBlur={(e) => void updateItem(item.id, { assignee: e.target.value })}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-1.5"
                />
                <input
                  type="text"
                  defaultValue={item.deadline}
                  aria-label="Deadline"
                  onBlur={(e) => void updateItem(item.id, { deadline: e.target.value })}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-1.5"
                />
                <select
                  value={item.status}
                  onChange={(e) =>
                    void updateItem(item.id, { status: e.target.value as ActionItem['status'] })
                  }
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2 py-1.5"
                >
                  <option value="pending_confirmation">Pending Confirm</option>
                  <option value="in_progress">In Progress</option>
                  <option value="completed">Completed</option>
                </select>
              </div>

              <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                <span className="inline-flex items-center gap-1">
                  {item.status === 'completed' ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                  ) : (
                    <Clock className="h-3.5 w-3.5 text-amber-400" />
                  )}
                  Priority: <strong className="uppercase">{item.priority}</strong>
                </span>
                <button
                  type="button"
                  onClick={() =>
                    void updateItem(item.id, {
                      status: item.status === 'completed' ? 'in_progress' : 'completed',
                    })
                  }
                  className="text-violet-400 hover:underline"
                >
                  {item.status === 'completed' ? 'Reopen' : 'Mark Completed'}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
