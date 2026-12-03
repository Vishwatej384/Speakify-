import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { AuthPage } from '@/components/AuthPage'
import { CaptionItem } from '@/components/CaptionItem'
import { ToastProvider } from '@/components/Toast'
import { LiveCaptionsPage } from '@/pages/LiveCaptionsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { AuthProvider } from '@/stores/AuthContext'
import type { TranscriptSegment } from '@/types'

describe('Speakify AuthPage & CaptionItem', () => {
  it('renders Sign In and switches to Create Account signup form', () => {
    render(
      <ToastProvider>
        <AuthProvider>
          <AuthPage />
        </AuthProvider>
      </ToastProvider>
    )

    expect(screen.getByRole('heading', { level: 1 })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Sign In to Workspace/i })).toBeTruthy()

    const createTab = screen.getByRole('button', { name: /Create Account/i })
    fireEvent.click(createTab)

    expect(screen.getByLabelText(/Full Name/i)).toBeTruthy()
    expect(screen.getByLabelText(/Username/i)).toBeTruthy()
    expect(screen.getByLabelText(/Email Address/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Create Local Account/i })).toBeTruthy()
  })

  it('renders Telugu-English code-switched caption with overlap warning & translation', () => {
    const seg: TranscriptSegment = {
      id: 'seg-1',
      session_id: 'sess-1',
      seq_index: 0,
      start_time: 5.0,
      end_time: 10.2,
      text: 'The demo is on Friday. వీడియో నేను గురువారం పంపిస్తాను.',
      original_text: 'The demo is on Friday. వీడియో నేను గురువారం పంపిస్తాను.',
      translated_text: 'The demo is on Friday. I will send the video on Thursday.',
      translation_language: 'en',
      translation_uncertain: false,
      translation_note: null,
      language: 'te',
      language_confidence: 0.91,
      language_uncertain: false,
      code_switched: true,
      speaker_label: 'Speaker 2',
      speaker_uncertain: false,
      overlapping_speech: true,
      confidence: 0.87,
      is_final: true,
      is_edited: false,
      entities: [],
      words: [],
      inference_mode: 'adaptive',
      inference_ms: 310,
      snr_db: 18.5,
    }

    render(<CaptionItem segment={seg} translationLayout="side-by-side" />)
    expect(screen.getByText(/Speaker 2/)).toBeTruthy()
    expect(screen.getByText(/Overlapping speech detected/)).toBeTruthy()
    expect(screen.getByText(/TE\+MIX/i)).toBeTruthy()
    expect(screen.getByText(/I will send the video on Thursday/)).toBeTruthy()
  })

  it('renders LiveCaptionsPage with explicit consent checkbox, E2E telemetry label, and accessibility stage', () => {
    render(
      <ToastProvider>
        <AuthProvider>
          <LiveCaptionsPage />
        </AuthProvider>
      </ToastProvider>
    )

    expect(screen.getByText(/I consent to local microphone capture/i)).toBeTruthy()
    expect(screen.getByText(/E2E Caption:/i)).toBeTruthy()
    expect(screen.getByText(/EN Locked/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Smart Setup/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Mic Test/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Enter accessibility full-screen/i })).toBeTruthy()

    // Open Smart Session Configuration modal and verify templates render
    fireEvent.click(screen.getByRole('button', { name: /Smart Setup/i }))
    expect(screen.getByText(/Smart Session Configuration/i)).toBeTruthy()
    expect(screen.getByText(/College Lecture/i)).toBeTruthy()
    expect(screen.getByText(/Multilingual Conversation/i)).toBeTruthy()
  })

  it('renders accessibility reduced motion & large text controls in SettingsPage', () => {
    render(
      <ToastProvider>
        <AuthProvider>
          <SettingsPage />
        </AuthProvider>
      </ToastProvider>
    )

    expect(screen.getByLabelText(/Reduced Motion/i)).toBeTruthy()
    expect(screen.getByLabelText(/Large Text/i)).toBeTruthy()
  })
})
