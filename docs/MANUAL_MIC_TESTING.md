# Manual Microphone & Real-World Testing Checklist

Automated Pytest, Vitest, and browser QA cannot simulate a physical microphone or live human Telugu–English voice. Follow these steps on your Mac to complete manual verification:

## 1. Launch Speakify Natively (for Apple M4 MLX Acceleration)
```bash
./scripts/run_dev.sh
```
Open `http://localhost:5173`, sign in (or create an account), and confirm Overview displays **Apple M4 (`16 GB · mlx (small)`)**.

## 2. Live Microphone & Consent Gate Test
1. Go to **Live Captions**.
2. Click **Start Captioning** *without* checking `"I consent to local microphone capture"` → confirm it blocks capture and prompts for consent.
3. Check consent (leave `"Save Consented Audio"` unchecked first) and click **Start Captioning**. Grant macOS/browser microphone permission.
4. Speak continuously for 10 seconds → confirm the 32-bar waveform animates, **Live Partial Hypothesis** updates while speaking, and finalized timestamped cards appear after pauses without duplicated boundary words.
5. Test **Pause**, **Resume**, and **Stop**.

## 3. Telugu–English Code-Switching Test
Speak clearly:
> *"The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను."*
- Verify `small` vs `large-v3-turbo` (`SPEAKIFY_ASR_MODEL=large-v3-turbo` in `.env` for native Telugu script preservation).
- Verify Speakify preserves original script/text without silently translating.

## 4. Background Noise Suppression A/B Test
1. Turn on a room fan or play ambient traffic audio nearby.
2. Speak with **Noise Suppression** unchecked and observe `Audio SNR (dB)` and captions.
3. Toggle **Noise Suppression** ON live → confirm SNR telemetry improves and stationary hum diminishes (note: competing background voices are flagged, not magically separated).

## 5. Multi-Speaker, Overlap & Accessibility Stage Test
1. Have two people speak in turn → confirm `Speaker 1` and `Speaker 2` receive distinct colored badges; rename `Speaker 1` via **Assign Participant Name**.
2. Have both people speak simultaneously → verify `"Overlapping speech detected — please confirm this statement."` warning appears.
3. Click **Accessibility Stage**, test **A+ / A-**, **High Contrast**, scroll up to test **Return to Live Captions**, and press `Esc` to exit.

## 6. Multi-Device Live Room (LAN) Test
1. Check **Host Live Room** before starting a session, then open **Meeting Rooms** → **Generate Room & QR**.
2. Scan the QR code from a phone on the same Wi-Fi (or open `http://<mac-local-ip>:5173/?room=<CODE>`) in read-only mode and verify live captions broadcast in real time.
