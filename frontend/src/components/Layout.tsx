import React, { useState } from 'react'
import {
  Activity,
  BookOpen,
  CheckSquare,
  Contrast,
  FileAudio,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Mic,
  Moon,
  Radio,
  Settings,
  Sun,
  X,
} from 'lucide-react'
import { SpeakifyLogo } from '@/components/SpeakifyLogo'
import { useAuth } from '@/stores/AuthContext'

export type NavSection =
  | 'overview'
  | 'live'
  | 'rooms'
  | 'history'
  | 'ai'
  | 'actions'
  | 'upload'
  | 'analytics'
  | 'vocabulary'
  | 'settings'

export const NAV_ITEMS: Array<{ id: NavSection; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'live', label: 'Live Captions', icon: Mic },
  { id: 'rooms', label: 'Meeting Rooms', icon: Radio },
  { id: 'history', label: 'Session History', icon: History },
  { id: 'ai', label: 'Conversation AI', icon: MessageSquareText },
  { id: 'actions', label: 'Action Items', icon: CheckSquare },
  { id: 'upload', label: 'Audio Transcription', icon: FileAudio },
  { id: 'analytics', label: 'AI Analytics', icon: Activity },
  { id: 'vocabulary', label: 'Vocabulary', icon: BookOpen },
  { id: 'settings', label: 'Settings', icon: Settings },
]

interface LayoutProps {
  active: NavSection
  onNavigate: (section: NavSection) => void
  children: React.ReactNode
}

export const Layout: React.FC<LayoutProps> = ({ active, onNavigate, children }) => {
  const { user, logout, theme, setTheme } = useAuth()
  const [mobileOpen, setMobileOpen] = useState(false)

  const handleSelect = (id: NavSection) => {
    onNavigate(id)
    setMobileOpen(false)
  }

  return (
    <div className="min-h-screen flex bg-[var(--bg-app)] text-[var(--text-primary)]">
      {/* Desktop Sidebar */}
      <aside
        aria-label="Primary Navigation"
        className="hidden lg:flex lg:w-64 lg:flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] shrink-0"
      >
        <div className="p-5 border-b border-[var(--border-subtle)]">
          <SpeakifyLogo size={34} showWordmark showTagline />
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const isActive = active === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`w-full flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? 'bg-violet-600 text-white shadow-sm shadow-violet-600/30'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-4 border-t border-[var(--border-subtle)] space-y-3">
          <div className="flex items-center justify-between gap-2 rounded-xl bg-[var(--bg-elevated)] p-1.5">
            <button
              type="button"
              onClick={() => setTheme('dark')}
              aria-label="Switch to dark theme"
              className={`flex-1 flex items-center justify-center py-1.5 rounded-lg text-xs ${theme === 'dark' ? 'bg-violet-600 text-white' : 'text-[var(--text-secondary)]'}`}
            >
              <Moon className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setTheme('light')}
              aria-label="Switch to light theme"
              className={`flex-1 flex items-center justify-center py-1.5 rounded-lg text-xs ${theme === 'light' ? 'bg-violet-600 text-white' : 'text-[var(--text-secondary)]'}`}
            >
              <Sun className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setTheme('high-contrast')}
              aria-label="Switch to high-contrast theme"
              className={`flex-1 flex items-center justify-center py-1.5 rounded-lg text-xs ${theme === 'high-contrast' ? 'bg-violet-600 text-white' : 'text-[var(--text-secondary)]'}`}
            >
              <Contrast className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="text-xs font-semibold truncate">{user?.full_name}</p>
              <p className="text-[11px] text-[var(--text-secondary)] truncate">@{user?.username}</p>
            </div>
            <button
              type="button"
              onClick={logout}
              aria-label="Sign out"
              title="Sign out"
              className="p-2 rounded-lg text-[var(--text-secondary)] hover:text-rose-400 hover:bg-rose-500/10 transition"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <div className="relative w-72 max-w-full bg-[var(--bg-surface)] border-r border-[var(--border-subtle)] flex flex-col z-10">
            <div className="p-4 border-b border-[var(--border-subtle)] flex items-center justify-between">
              <SpeakifyLogo size={30} showWordmark />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="p-1.5 rounded-lg text-[var(--text-secondary)]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon
                const isActive = active === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelect(item.id)}
                    className={`w-full flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium ${
                      isActive
                        ? 'bg-violet-600 text-white'
                        : 'text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </button>
                )
              })}
            </nav>
            <div className="p-4 border-t border-[var(--border-subtle)] flex items-center justify-between">
              <span className="text-xs font-medium truncate">{user?.full_name}</span>
              <button
                type="button"
                onClick={logout}
                className="text-xs text-rose-400 font-medium flex items-center gap-1"
              >
                <LogOut className="h-3.5 w-3.5" /> Sign Out
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden flex items-center justify-between px-4 py-3 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation menu"
            className="p-2 rounded-lg border border-[var(--border-subtle)]"
          >
            <Menu className="h-5 w-5" />
          </button>
          <SpeakifyLogo size={28} showWordmark />
          <div className="w-9" />
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  )
}
