import React, { useEffect, useRef, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Copy, Globe, Radio, RefreshCw, Users, Wifi, WifiOff } from 'lucide-react'
import { apiRequest, getWsBaseUrl, issueWsTicket } from '@/services/api'
import { useAuth } from '@/stores/AuthContext'
import { useToast } from '@/components/Toast'
import type { SpeechSession, TranscriptSegment } from '@/types'

interface RoomSummary {
  room_code: string
  session_id: string
  title: string
  participant_count: number
  expires_at: string
  participants: Array<{
    client_id: string
    display_name: string
    role: string
    preferred_translation: string | null
  }>
}

export const RoomsPage: React.FC = () => {
  const { user } = useAuth()
  const { notify } = useToast()

  const [sessions, setSessions] = useState<SpeechSession[]>([])
  const [selectedSessionId, setSelectedSessionId] = useState('')
  const [activeRooms, setActiveRooms] = useState<RoomSummary[]>([])
  const [hostedRoom, setHostedRoom] = useState<RoomSummary | null>(null)

  // Join room state
  const [joinCode, setJoinCode] = useState(() => {
    const params = new URLSearchParams(window.location.search)
    return params.get('room') || ''
  })
  const [displayName, setDisplayName] = useState(user?.full_name || 'Participant')
  const [role, setRole] = useState<'readonly' | 'participant'>('readonly')
  const [viewerTranslation, setViewerTranslation] = useState('')
  const [connectedRoom, setConnectedRoom] = useState<RoomSummary | null>(null)
  const [roomStatus, setRoomStatus] = useState<'disconnected' | 'connecting' | 'connected'>('disconnected')
  const [roomFeed, setRoomFeed] = useState<TranscriptSegment[]>([])
  const [personalTranslations, setPersonalTranslations] = useState<Record<string, string>>({})

  const wsRef = useRef<WebSocket | null>(null)

  const loadData = async () => {
    try {
      const [sRes, rRes] = await Promise.all([
        apiRequest<{ sessions: SpeechSession[] }>('/api/sessions'),
        apiRequest<{ rooms: RoomSummary[] }>('/api/rooms'),
      ])
      setSessions(sRes.sessions)
      if (!selectedSessionId && sRes.sessions.length > 0) {
        setSelectedSessionId(sRes.sessions[0].id)
      }
      setActiveRooms(rRes.rooms)
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadData()
    return () => {
      wsRef.current?.close()
    }
  }, [])

  const handleHostRoom = async () => {
    if (!selectedSessionId) return
    try {
      const res = await apiRequest<{ room: RoomSummary }>(`/api/sessions/${selectedSessionId}/room`, {
        method: 'POST',
      })
      setHostedRoom(res.room)
      setJoinCode(res.room.room_code)
      notify(`Room ${res.room.room_code} ready for multi-device sharing`, 'success')
      void loadData()
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to create room', 'error')
    }
  }

  const handleJoinRoom = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!joinCode.trim()) return
    wsRef.current?.close()
    setRoomStatus('connecting')

    const code = joinCode.trim().toUpperCase()
    let effectiveRole: string = role
    let ticketParam = ''
    if (user && hostedRoom?.room_code === code) {
      try {
        const ticket = await issueWsTicket('room', code)
        ticketParam = `&ticket=${encodeURIComponent(ticket)}`
        effectiveRole = 'host'
      } catch {
        // Fallback to non-host viewer if host ticket cannot be issued
      }
    }
    const wsUrl = `${getWsBaseUrl()}/ws/rooms/${code}?name=${encodeURIComponent(
      displayName || 'Viewer'
    )}&role=${effectiveRole}&translation=${encodeURIComponent(viewerTranslation)}${ticketParam}`
    const ws = new WebSocket(wsUrl)
    wsRef.current = ws

    ws.onopen = () => {
      setRoomStatus('connected')
      notify(`Joined room ${code}`, 'success')
    }

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data as string)
        if (msg.type === 'room_history') {
          setConnectedRoom(msg.room)
          setRoomFeed(msg.segments || [])
        } else if (msg.type === 'room_state') {
          setConnectedRoom(msg.room)
        } else if (msg.type === 'caption' && msg.is_final) {
          setRoomFeed((prev) => [...prev, msg])
          if (viewerTranslation && ws.readyState === WebSocket.OPEN) {
            ws.send(
              JSON.stringify({
                type: 'translate_segment',
                segment_id: msg.id,
                text: msg.text,
                source_lang: msg.language,
                target: viewerTranslation,
              })
            )
          }
        } else if (msg.type === 'room_personal_translation' && msg.segment_id && msg.translated_text) {
          setPersonalTranslations((prev) => ({
            ...prev,
            [msg.segment_id]: msg.translated_text,
          }))
        }
      } catch {
        // ignore
      }
    }

    ws.onclose = () => {
      setRoomStatus('disconnected')
    }
  }

  const joinUrl = hostedRoom
    ? `${window.location.origin}/?room=${hostedRoom.room_code}`
    : ''

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Multi-Device Live Rooms</h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1">
          Host a live caption room on your local network or join via room code, URL, or QR code with independent translation preferences.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Host a Room */}
        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Radio className="h-5 w-5 text-violet-400" />
            <h2 className="text-base font-semibold">Host Caption Room</h2>
          </div>

          <div className="flex flex-col sm:flex-row gap-2">
            <select
              value={selectedSessionId}
              onChange={(e) => setSelectedSessionId(e.target.value)}
              className="flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
            >
              {sessions.length === 0 ? (
                <option value="">Create a session first</option>
              ) : (
                sessions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} ({s.status})
                  </option>
                ))
              )}
            </select>
            <button
              type="button"
              onClick={() => void handleHostRoom()}
              disabled={!selectedSessionId}
              className="rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 px-4 py-2 text-xs font-semibold text-white"
            >
              Generate Room & QR
            </button>
          </div>

          {hostedRoom && (
            <div className="rounded-xl border border-violet-500/30 bg-[var(--bg-app)] p-4 flex flex-col sm:flex-row items-center gap-5">
              <div className="bg-white p-2.5 rounded-xl shrink-0">
                <QRCodeSVG value={joinUrl} size={116} />
              </div>
              <div className="space-y-2 min-w-0 flex-1">
                <p className="text-xs text-[var(--text-secondary)]">Room Code</p>
                <p className="text-2xl font-bold font-mono tracking-widest text-violet-400">
                  {hostedRoom.room_code}
                </p>
                <div className="flex items-center gap-2">
                  <code className="text-[11px] bg-[var(--bg-surface)] px-2 py-1 rounded truncate flex-1">
                    {joinUrl}
                  </code>
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard.writeText(joinUrl)
                      notify('Room join URL copied', 'success')
                    }}
                    className="p-1.5 rounded-lg border border-[var(--border-subtle)] hover:bg-[var(--bg-elevated)]"
                    aria-label="Copy room link"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Expires: {new Date(hostedRoom.expires_at).toLocaleTimeString()} · Active viewers:{' '}
                  {hostedRoom.participant_count}
                </p>
              </div>
            </div>
          )}

          {activeRooms.length > 0 && (
            <div className="space-y-2 pt-2">
              <div className="flex items-center justify-between text-xs font-medium text-[var(--text-secondary)]">
                <span>Your Active Rooms</span>
                <button type="button" onClick={() => void loadData()} className="hover:text-white">
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
              </div>
              {activeRooms.map((r) => (
                <div
                  key={r.room_code}
                  className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 flex items-center justify-between text-xs"
                >
                  <div>
                    <span className="font-mono font-bold text-violet-400">{r.room_code}</span>{' '}
                    <span className="text-[var(--text-secondary)]">· {r.title}</span>
                  </div>
                  <span className="inline-flex items-center gap-1 font-mono">
                    <Users className="h-3.5 w-3.5" /> {r.participant_count}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Join a Room */}
        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Globe className="h-5 w-5 text-cyan-400" />
              <h2 className="text-base font-semibold">Join Live Room</h2>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                roomStatus === 'connected'
                  ? 'bg-emerald-500/15 text-emerald-400'
                  : 'bg-slate-700/40 text-[var(--text-secondary)]'
              }`}
            >
              {roomStatus === 'connected' ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {roomStatus}
            </span>
          </div>

          <form onSubmit={handleJoinRoom} className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <input
              type="text"
              value={joinCode}
              onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
              placeholder="Room Code (e.g. A7K9P2)"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 font-mono uppercase"
            />
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Your Name"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as 'readonly' | 'participant')}
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="readonly">Read-Only Participant</option>
              <option value="participant">Interactive Participant</option>
            </select>
            <select
              value={viewerTranslation}
              onChange={(e) => {
                setViewerTranslation(e.target.value)
                if (wsRef.current?.readyState === WebSocket.OPEN) {
                  wsRef.current.send(
                    JSON.stringify({ type: 'set_translation', target: e.target.value || null })
                  )
                }
              }}
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="">Independent Translation: Original</option>
              <option value="en">Translate to English</option>
              <option value="te">Translate to Telugu</option>
              <option value="hi">Translate to Hindi</option>
              <option value="ta">Translate to Tamil</option>
            </select>
            <button
              type="submit"
              className="sm:col-span-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 px-4 py-2 text-xs font-semibold text-white"
            >
              {roomStatus === 'connected' ? 'Reconnect to Room' : 'Join Room'}
            </button>
          </form>

          {/* Live Room Feed */}
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3 h-64 overflow-y-auto space-y-2.5">
            {roomFeed.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)] text-center py-12">
                {connectedRoom
                  ? `Connected to "${connectedRoom.title}" (${connectedRoom.participant_count} participant(s)). Waiting for captions...`
                  : 'Enter a room code to receive synchronized live captions.'}
              </p>
            ) : (
              roomFeed.map((seg) => (
                <div key={seg.id} className="rounded-lg bg-[var(--bg-surface)] p-2.5 text-xs space-y-1">
                  <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                    <span className="font-semibold text-violet-400">{seg.speaker_label}</span>
                    <span className="font-mono">{seg.language}</span>
                  </div>
                  <p className="text-sm">{seg.text}</p>
                  {(personalTranslations[seg.id] || seg.translated_text) && (
                    <p className="text-cyan-400 text-xs">
                      → {personalTranslations[seg.id] || seg.translated_text}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
