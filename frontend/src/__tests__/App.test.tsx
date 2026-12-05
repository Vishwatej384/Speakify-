import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { AuthPage } from '@/components/AuthPage'
import { CaptionItem } from '@/components/CaptionItem'
import { OnboardingWizard } from '@/components/OnboardingWizard'
import { ToastProvider } from '@/components/Toast'
import { LiveCaptionsPage } from '@/pages/LiveCaptionsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { AuthProvider } from '@/stores/AuthContext'
import type { HardwareProfile, TranscriptSegment } from '@/types'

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

  it('renders accessibility reduced motion, large text, and V3 hardware calibration controls in SettingsPage', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          hardware: {
            os_name: 'Windows',
            os_version: '11',
            architecture: 'AMD64',
            cpu_brand: 'Intel Core i5-1240P',
            cpu_cores_physical: 12,
            cpu_cores_logical: 16,
            ram_total_gb: 16,
            is_apple_silicon: false,
            gpu_vendor: 'Intel Integrated',
            gpu_name: 'Iris Xe',
            mlx_available: false,
            cuda_available: false,
            available_backends: ['faster-whisper-cpu'],
            recommended_backend: 'faster-whisper',
            recommended_model: 'small',
            recommended_compute_type: 'int8',
            ollama_installed: false,
          },
          speech_engine: {
            backend: 'faster-whisper',
            model: 'small',
            compute_type: 'int8',
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    )

    try {
      render(
        <ToastProvider>
          <AuthProvider>
            <SettingsPage />
          </AuthProvider>
        </ToastProvider>
      )

      expect(screen.getByLabelText(/Reduced Motion/i)).toBeTruthy()
      expect(screen.getByLabelText(/Large Text/i)).toBeTruthy()
      expect(await screen.findByRole('button', { name: /Run Host Calibration/i })).toBeTruthy()
    } finally {
      fetchSpy.mockRestore()
    }
  })

  it('shows explicit remote audio processing consent when deployment_mode is hosted', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 'ready',
          deployment_mode: 'hosted',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    )

    try {
      render(
        <ToastProvider>
          <AuthProvider>
            <LiveCaptionsPage />
          </AuthProvider>
        </ToastProvider>
      )

      expect(
        await screen.findByText(/I consent to remote audio processing \(Hosted Mode\)/i)
      ).toBeTruthy()
    } finally {
      fetchSpy.mockRestore()
    }
  })

  it('walks through the 5-step V3 OnboardingWizard across hardware, model skip, languages, mic, and finish', () => {
    const hw: HardwareProfile = {
      os_name: 'Linux',
      os_version: '6.8',
      architecture: 'x86_64',
      cpu_brand: 'AMD Ryzen 5 5500U',
      cpu_cores_physical: 6,
      cpu_cores_logical: 12,
      ram_total_gb: 8,
      ram_available_gb: 4.5,
      free_disk_gb: 42,
      is_apple_silicon: false,
      gpu_vendor: 'AMD Integrated',
      mlx_available: false,
      cuda_available: false,
      acceleration_verified: false,
      available_backends: ['faster-whisper-cpu'],
      recommended_backend: 'faster-whisper',
      recommended_model: 'base',
      recommended_compute_type: 'int8',
      ollama_installed: false,
    }
    const onClose = vi.fn()
    const onStartLive = vi.fn()

    render(
      <ToastProvider>
        <AuthProvider>
          <OnboardingWizard open hardware={hw} onClose={onClose} onStartLive={onStartLive} />
        </AuthProvider>
      </ToastProvider>
    )

    // Step 1: Hardware compatibility
    expect(screen.getByText(/Step 1 of 5/i)).toBeTruthy()
    expect(screen.getByText(/AMD Ryzen 5 5500U/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Next Step/i }))

    // Step 2: Models & optional AI skip checkbox
    expect(screen.getByText(/Step 2 of 5/i)).toBeTruthy()
    expect(screen.getByText(/Skip optional translation/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Next Step/i }))

    // Step 3: Spoken languages & processing mode
    expect(screen.getByText(/Step 3 of 5/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Next Step/i }))

    // Step 4: Mic check
    expect(screen.getByText(/Step 4 of 5/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Test Microphone Permission/i })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Next Step/i }))

    // Step 5: Summary & Launch
    expect(screen.getByText(/Step 5 of 5/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Save & Open Live Studio/i })).toBeTruthy()
  })
})
