import React, { useState } from 'react'
import { AuthPage } from '@/components/AuthPage'
import { Layout, type NavSection } from '@/components/Layout'
import { ToastProvider } from '@/components/Toast'
import { ActionItemsPage } from '@/pages/ActionItemsPage'
import { AnalyticsPage } from '@/pages/AnalyticsPage'
import { AudioUploadPage } from '@/pages/AudioUploadPage'
import { ConversationAIPage } from '@/pages/ConversationAIPage'
import { HistoryPage } from '@/pages/HistoryPage'
import { LiveCaptionsPage } from '@/pages/LiveCaptionsPage'
import { OverviewPage } from '@/pages/OverviewPage'
import { RoomsPage } from '@/pages/RoomsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { VocabularyPage } from '@/pages/VocabularyPage'
import { AuthProvider, useAuth } from '@/stores/AuthContext'

const AppShell: React.FC = () => {
  const { user, loading } = useAuth()
  const [section, setSection] = useState<NavSection>(() => {
    const params = new URLSearchParams(window.location.search)
    return params.get('room') ? 'rooms' : 'overview'
  })
  const [focusedSessionId, setFocusedSessionId] = useState<string | null>(null)

  const handleNavigate = (next: NavSection, sessionId?: string) => {
    if (sessionId) setFocusedSessionId(sessionId)
    setSection(next)
  }

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg-app)] text-[var(--text-primary)]">
        <div className="text-sm text-[var(--text-secondary)] animate-pulse">
          Loading Speakify workspace...
        </div>
      </div>
    )
  }

  if (!user) {
    return <AuthPage />
  }

  return (
    <Layout active={section} onNavigate={(s) => handleNavigate(s)}>
      {section === 'overview' && <OverviewPage onNavigate={handleNavigate} />}
      {section === 'live' && <LiveCaptionsPage />}
      {section === 'rooms' && <RoomsPage />}
      {section === 'history' && <HistoryPage initialSessionId={focusedSessionId} />}
      {section === 'ai' && <ConversationAIPage />}
      {section === 'actions' && <ActionItemsPage />}
      {section === 'upload' && <AudioUploadPage onNavigate={handleNavigate} />}
      {section === 'analytics' && <AnalyticsPage />}
      {section === 'vocabulary' && <VocabularyPage />}
      {section === 'settings' && <SettingsPage />}
    </Layout>
  )
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <AppShell />
      </AuthProvider>
    </ToastProvider>
  )
}

export default App
