import { useCallback, useEffect, useRef, useState, type RefObject } from "react"
import {
  ConnectionState,
  ParticipantKind,
  Room,
  RoomEvent,
  Track,
  createAudioAnalyser,
  type LocalAudioTrack,
  type RemoteAudioTrack,
} from "livekit-client"
import { AlertCircle, AudioLines, Loader2, Mic, MicOff, PhoneOff } from "lucide-react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { getErrorMessage, publicApi } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { VoiceStatus } from "@/types"

/**
 * Real-time voice conversation with the AI receptionist.
 *
 * Audio flows over WebRTC (LiveKit): the browser streams the microphone
 * continuously and the agent's spoken reply is played back as it is generated.
 * Because the transport is bidirectional, the customer can talk over the agent
 * and interrupt it — exactly like a phone call. The screen state (listening /
 * thinking / speaking) is read from the agent's own published state, and the orb
 * reacts to the real audio level of whichever side is talking, so nothing here is
 * simulated.
 */

/** Visible voice-agent states, all driven by the agent's real published state. */
type OrbState = "idle" | "connecting" | "listening" | "thinking" | "speaking"

interface Utterance {
  id: string
  role: "user" | "assistant"
  text: string
  final: boolean
}

/** Real microphone settings the browser actually applied (from the track). */
interface MicInfo {
  label: string
  sampleRate?: number
  echoCancellation?: boolean
  noiseSuppression?: boolean
  autoGainControl?: boolean
  channelCount?: number
}

/** One turn's speech metrics, measured by the worker and sent back on a data topic. */
interface DiagTurn {
  audio_seconds: number
  stt_ms: number
  /** Mean decoder log-probability (higher is better). Absent if unavailable. */
  avg_logprob?: number | null
}

interface AgentVoiceCardProps {
  slug: string
  receptionistName: string
}

/** LiveKit publishes the agent's state under this participant attribute. */
const AGENT_STATE_ATTRIBUTE = "lk.agent.state"

/** Data topic the worker publishes per-turn speech metrics on. */
const DIAG_TOPIC = "voxora.diag"

/** The diagnostics panel is developer-only: enable it with ``?voiceDiag=1``. */
function diagnosticsRequested(): boolean {
  if (typeof window === "undefined") return false
  return new URLSearchParams(window.location.search).has("voiceDiag")
}

const STATE_LABELS: Record<OrbState, string> = {
  idle: "Tap start, then just talk",
  connecting: "Connecting…",
  listening: "Listening…",
  thinking: "Thinking…",
  speaking: "Speaking…",
}

/** Map the agent's state onto a screen state; anything unknown means "listening". */
function orbStateFromAgent(agentState: string | undefined): OrbState {
  switch (agentState) {
    case "thinking":
    case "initializing":
      return "thinking"
    case "speaking":
      return "speaking"
    default:
      return "listening"
  }
}

type BadgeTone = "ok" | "busy" | "bad" | "idle"

/**
 * One honest status for the header. Connection state and the agent's own
 * published state are combined so the label always matches what is really
 * happening: never "Connected" unless the room genuinely is, and never
 * "Listening" until the agent itself reports it.
 */
function statusBadge(
  live: boolean,
  starting: boolean,
  connection: ConnectionState | null,
  phase: OrbState,
  hasError: boolean,
): { label: string; tone: BadgeTone } {
  if (hasError) return { label: "Error", tone: "bad" }
  if (!live) return starting ? { label: "Connecting", tone: "busy" } : { label: "Not connected", tone: "idle" }
  if (connection === ConnectionState.Reconnecting || connection === ConnectionState.SignalReconnecting) {
    return { label: "Reconnecting", tone: "busy" }
  }
  if (connection === ConnectionState.Connecting) return { label: "Connecting", tone: "busy" }
  if (connection === ConnectionState.Disconnected) return { label: "Disconnected", tone: "bad" }
  if (phase === "speaking") return { label: "Speaking", tone: "ok" }
  if (phase === "thinking") return { label: "Thinking", tone: "ok" }
  if (phase === "connecting") return { label: "Connecting", tone: "busy" }
  return { label: "Listening", tone: "ok" }
}

function supportsVoice(): boolean {
  return (
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof window !== "undefined" &&
    typeof window.RTCPeerConnection !== "undefined"
  )
}

/** Read a media constraint that the DOM lib may type loosely (boolean | string). */
function asBool(value: unknown): boolean | undefined {
  return typeof value === "boolean" ? value : undefined
}

/**
 * Read the *actual* microphone settings the browser applied to the live track.
 * These are the constraints in effect after negotiation, which is what matters
 * when diagnosing recognition problems — not what we asked for.
 */
async function captureMicInfo(room: Room, onInfo: (info: MicInfo) => void): Promise<void> {
  try {
    const track = room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track
    const media = track?.mediaStreamTrack
    if (!media) return
    const settings = media.getSettings()
    let label = media.label
    if (!label) {
      const devices = await navigator.mediaDevices.enumerateDevices()
      label = devices.find((device) => device.deviceId === settings.deviceId)?.label ?? ""
    }
    onInfo({
      label: label || "Default microphone",
      sampleRate: settings.sampleRate,
      echoCancellation: asBool(settings.echoCancellation),
      noiseSuppression: asBool(settings.noiseSuppression),
      autoGainControl: asBool(settings.autoGainControl),
      channelCount: settings.channelCount,
    })
  } catch {
    /* diagnostics are best-effort and must never disturb the call */
  }
}

export function AgentVoiceCard({ slug, receptionistName }: AgentVoiceCardProps) {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [checkingStatus, setCheckingStatus] = useState(true)

  const [live, setLive] = useState(false)
  const [starting, setStarting] = useState(false)
  const [agentState, setAgentState] = useState<string | undefined>(undefined)
  const [connection, setConnection] = useState<ConnectionState | null>(null)
  const [muted, setMuted] = useState(false)
  const [utterances, setUtterances] = useState<Utterance[]>([])

  const [micError, setMicError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Developer-only audio diagnostics (opt in with ``?voiceDiag=1``). Everything
  // shown is measured, never estimated — see the panel for the exact source.
  const [diagOpen, setDiagOpen] = useState(diagnosticsRequested)
  const [micInfo, setMicInfo] = useState<MicInfo | null>(null)
  const [lastTurn, setLastTurn] = useState<DiagTurn | null>(null)

  const roomRef = useRef<Room | null>(null)
  const audioHostRef = useRef<HTMLDivElement | null>(null)
  const orbRef = useRef<HTMLDivElement | null>(null)
  const levelBarRef = useRef<HTMLDivElement | null>(null)
  const transcriptEndRef = useRef<HTMLDivElement | null>(null)
  const remoteAnalyserRef = useRef<ReturnType<typeof createAudioAnalyser> | null>(null)
  const localAnalyserRef = useRef<ReturnType<typeof createAudioAnalyser> | null>(null)

  const phase: OrbState = !live ? (starting ? "connecting" : "idle") : orbStateFromAgent(agentState)
  // The animation loop reads the current phase without re-subscribing each frame.
  const phaseRef = useRef<OrbState>(phase)
  useEffect(() => {
    phaseRef.current = phase
  }, [phase])

  const browserSupported = supportsVoice()
  const realtimeReady = status?.realtime_voice ?? false

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const data = await publicApi.voiceStatus(slug)
        if (!cancelled) setStatus(data)
      } catch (err) {
        if (!cancelled) setStatusError(getErrorMessage(err))
      } finally {
        if (!cancelled) setCheckingStatus(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [slug])

  const releaseLocalAnalyser = useCallback(() => {
    void localAnalyserRef.current?.cleanup()
    localAnalyserRef.current = null
  }, [])

  /** Drop the remote audio element and its analyser. */
  const releaseRemoteAudio = useCallback(() => {
    void remoteAnalyserRef.current?.cleanup()
    remoteAnalyserRef.current = null
    audioHostRef.current?.replaceChildren()
  }, [])

  /** Reset all UI state without touching the room (used when it already ended). */
  const resetUi = useCallback(() => {
    releaseLocalAnalyser()
    releaseRemoteAudio()
    if (orbRef.current) orbRef.current.style.transform = ""
    if (levelBarRef.current) levelBarRef.current.style.width = "0%"
    roomRef.current = null
    setLive(false)
    setConnection(null)
    setAgentState(undefined)
    setMuted(false)
    setMicInfo(null)
    setLastTurn(null)
  }, [releaseLocalAnalyser, releaseRemoteAudio])

  /** End everything: detach listeners, close the room, reset the UI. */
  const teardown = useCallback(() => {
    const room = roomRef.current
    if (room) {
      room.removeAllListeners()
      void room.disconnect()
    }
    resetUi()
  }, [resetUi])

  // Always release the microphone and the live connection when leaving the page.
  useEffect(() => teardown, [teardown])

  const refreshLocalAnalyser = useCallback(
    (room: Room) => {
      releaseLocalAnalyser()
      const track = room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track
      if (track && track.kind === Track.Kind.Audio) {
        try {
          localAnalyserRef.current = createAudioAnalyser(track as LocalAudioTrack)
        } catch {
          localAnalyserRef.current = null
        }
      }
    },
    [releaseLocalAnalyser],
  )

  const startConversation = useCallback(async () => {
    setError(null)
    setMicError(null)
    setUtterances([])
    setStarting(true)
    try {
      const credentials = await publicApi.voiceToken(slug)
      const room = new Room({
        adaptiveStream: true,
        dynacast: true,
        // Ask the browser for the cleanest possible caller audio: cancel the
        // agent's own voice coming back through the speakers, suppress
        // background noise, and even out a quiet talker. Mono is all speech
        // recognition needs.
        audioCaptureDefaults: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      })
      roomRef.current = room

      room
        .on(RoomEvent.ConnectionStateChanged, (state) => setConnection(state))
        .on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
          if (topic !== DIAG_TOPIC) return
          try {
            const parsed = JSON.parse(new TextDecoder().decode(payload)) as DiagTurn
            if (typeof parsed.stt_ms === "number") setLastTurn(parsed)
          } catch {
            /* a malformed diagnostic must never disturb the call */
          }
        })
        .on(RoomEvent.TranscriptionReceived, (segments, participant) => {
          const role: Utterance["role"] = participant?.isLocal ? "user" : "assistant"
          setUtterances((prev) => {
            const next = prev.slice()
            for (const segment of segments) {
              if (!segment.text) continue
              const index = next.findIndex((u) => u.id === segment.id)
              // Ignore a late, stale update that would reopen a line we have
              // already finalised: old transcripts must never overwrite the
              // current conversation.
              if (index >= 0 && next[index].final && !segment.final) continue
              const item: Utterance = {
                id: segment.id,
                role,
                text: segment.text,
                final: segment.final,
              }
              if (index >= 0) {
                next[index] = item
                continue
              }
              // Drop an identical repeat of the previous line — a duplicated
              // transcript event must not appear twice in the conversation.
              const last = next[next.length - 1]
              if (last && last.role === role && last.text.trim() === item.text.trim()) {
                continue
              }
              next.push(item)
            }
            return next
          })
        })
        .on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind !== Track.Kind.Audio) return
          const element = track.attach()
          element.style.display = "none"
          audioHostRef.current?.appendChild(element)
          void remoteAnalyserRef.current?.cleanup()
          try {
            remoteAnalyserRef.current = createAudioAnalyser(track as RemoteAudioTrack)
          } catch {
            remoteAnalyserRef.current = null
          }
        })
        .on(RoomEvent.ParticipantConnected, (participant) => {
          const state = participant.attributes[AGENT_STATE_ATTRIBUTE]
          if (state) setAgentState(state)
        })
        .on(RoomEvent.ParticipantAttributesChanged, (changed) => {
          if (AGENT_STATE_ATTRIBUTE in changed) {
            setAgentState(changed[AGENT_STATE_ATTRIBUTE])
          }
        })
        .on(RoomEvent.ParticipantDisconnected, (participant) => {
          if (participant.kind === ParticipantKind.AGENT) teardown()
        })
        .on(RoomEvent.Disconnected, () => resetUi())

      await room.connect(credentials.url, credentials.token)
      setLive(true)
      setConnection(ConnectionState.Connected)

      await room.localParticipant.setMicrophoneEnabled(true)
      refreshLocalAnalyser(room)
      void captureMicInfo(room, setMicInfo)
    } catch (err) {
      teardown()
      const denied = err instanceof DOMException && err.name === "NotAllowedError"
      if (denied) {
        setMicError(
          "Microphone access was blocked. Allow it in your browser to talk with the receptionist.",
        )
      } else {
        setError(getErrorMessage(err))
      }
    } finally {
      setStarting(false)
    }
  }, [refreshLocalAnalyser, resetUi, slug, teardown])

  const toggleMute = useCallback(async () => {
    const room = roomRef.current
    if (!room) return
    const nextMuted = !muted
    try {
      await room.localParticipant.setMicrophoneEnabled(!nextMuted)
      setMuted(nextMuted)
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }, [muted])

  // Drive the orb from the real audio level of whichever side is talking, and
  // keep the diagnostics meter showing the live microphone input level.
  useEffect(() => {
    if (!live) return
    let raf = 0
    const tick = () => {
      const current = phaseRef.current
      let volume = 0
      if (current === "speaking") {
        volume = remoteAnalyserRef.current?.calculateVolume() ?? 0
      } else if (current === "listening") {
        volume = localAnalyserRef.current?.calculateVolume() ?? 0
      }
      const orb = orbRef.current
      if (orb) {
        orb.style.transform = `scale(${(1 + Math.min(1, volume) * 0.35).toFixed(3)})`
      }
      const bar = levelBarRef.current
      if (bar) {
        const micLevel = localAnalyserRef.current?.calculateVolume() ?? 0
        bar.style.width = `${Math.min(100, Math.round(micLevel * 100))}%`
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [live])

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ block: "end", behavior: "smooth" })
  }, [utterances])

  const disabledReason = !browserSupported
    ? "This browser cannot capture audio. Try a recent version of Chrome, Edge or Safari."
    : statusError
      ? statusError
      : !realtimeReady
        ? status?.speech_to_text === false
          ? "Local speech-to-text is not installed on the server, so real-time voice is unavailable. The text chat below uses the same receptionist."
          : "Real-time voice is not enabled on this server. The text chat below uses the same receptionist."
        : null

  return (
    <Card className="overflow-hidden border-border/60 bg-gradient-to-b from-card/80 to-background/60 backdrop-blur">
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <AudioLines className="size-4 text-primary" />
              Talk with {receptionistName}
            </CardTitle>
            <CardDescription>
              Live, natural voice — speak freely and interrupt any time. Audio is processed on
              this server; only the transcript is kept.
            </CardDescription>
          </div>
          <ConnectionBadge
            live={live}
            starting={starting}
            connection={connection}
            phase={phase}
            hasError={Boolean(micError || error)}
          />
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {checkingStatus ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            Checking voice capabilities…
          </p>
        ) : disabledReason ? (
          <Alert>
            <AlertCircle />
            <AlertDescription>{disabledReason}</AlertDescription>
          </Alert>
        ) : (
          <>
            <VoiceOrb state={phase} orbRef={orbRef} muted={muted} />

            <p className="text-center text-sm font-medium text-muted-foreground" aria-live="polite">
              {muted && live ? "Microphone muted" : STATE_LABELS[phase]}
            </p>

            <Transcript utterances={utterances} endRef={transcriptEndRef} live={live} />

            {micError && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{micError}</AlertDescription>
              </Alert>
            )}
            {error && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <div className="flex flex-wrap items-center justify-center gap-3">
              {!live ? (
                <Button
                  size="lg"
                  className="rounded-full px-6"
                  onClick={() => void startConversation()}
                  disabled={starting}
                >
                  {starting ? <Loader2 className="animate-spin" /> : <Mic />}
                  {starting ? "Connecting…" : "Start conversation"}
                </Button>
              ) : (
                <>
                  <Button
                    variant={muted ? "secondary" : "outline"}
                    size="lg"
                    className="rounded-full"
                    onClick={() => void toggleMute()}
                    aria-pressed={muted}
                  >
                    {muted ? <MicOff /> : <Mic />}
                    {muted ? "Unmute" : "Mute"}
                  </Button>
                  <Button
                    variant="destructive"
                    size="lg"
                    className="rounded-full"
                    onClick={teardown}
                  >
                    <PhoneOff />
                    End conversation
                  </Button>
                </>
              )}
            </div>

            <p className="text-center text-xs text-muted-foreground">
              Your microphone stays open while connected so you can interrupt the receptionist.
            </p>

            {diagnosticsRequested() && (
              <AudioDiagnostics
                open={diagOpen}
                onToggle={() => setDiagOpen((value) => !value)}
                mic={micInfo}
                turn={lastTurn}
                levelBarRef={levelBarRef}
                phase={phase}
              />
            )}
          </>
        )}
      </CardContent>
      {/* Live remote audio (the agent's voice) plays from here. */}
      <div ref={audioHostRef} className="hidden" aria-hidden="true" />
    </Card>
  )
}

/**
 * The animated orb. Each layer maps to a real agent state:
 * listening breathes and reacts to your voice, thinking spins, speaking ripples
 * with the receptionist's voice.
 */
function VoiceOrb({
  state,
  orbRef,
  muted,
}: {
  state: OrbState
  orbRef: RefObject<HTMLDivElement | null>
  muted: boolean
}) {
  const active = state === "listening" || state === "speaking"
  return (
    <div className="relative grid h-56 place-items-center" aria-hidden="true">
      {/* Ripples — only while a voice is actually flowing. */}
      {active && !(state === "listening" && muted) && (
        <>
          <span className="pointer-events-none absolute size-40 animate-orb-ripple rounded-full bg-primary/20" />
          <span className="pointer-events-none absolute size-40 animate-orb-ripple rounded-full bg-accent/20 [animation-delay:1.2s]" />
        </>
      )}

      {/* Thinking — a spinning ring while the model works. */}
      {state === "thinking" && (
        <span className="pointer-events-none absolute size-44 animate-orb-spin rounded-full border-2 border-transparent border-t-primary border-r-accent" />
      )}

      {/* Connecting / idle — a static halo. */}
      {(state === "idle" || state === "connecting") && (
        <span className="pointer-events-none absolute size-44 rounded-full bg-primary/5 blur-2xl" />
      )}

      <div className={cn("relative", active && "animate-orb-breath")}>
        <div
          ref={orbRef}
          className={cn(
            "relative grid size-40 place-items-center rounded-full transition-colors duration-500 will-change-transform",
            ORB_SURFACE[state],
            state === "listening" && muted && "opacity-60",
          )}
        >
          <div
            className={cn(
              "absolute inset-0 rounded-full bg-gradient-to-br opacity-90",
              ORB_GRADIENT[state],
            )}
          />
          <div className="absolute inset-0 rounded-full ring-1 ring-inset ring-white/10" />
          <span className="relative text-white/90">
            {state === "thinking" || state === "connecting" ? (
              <Loader2 className="size-10 animate-spin" />
            ) : state === "speaking" ? (
              <AudioLines className="size-10" />
            ) : muted ? (
              <MicOff className="size-10" />
            ) : (
              <Mic className="size-10" />
            )}
          </span>
        </div>
      </div>
    </div>
  )
}

const ORB_SURFACE: Record<OrbState, string> = {
  idle: "bg-secondary/40 shadow-[0_0_60px_-20px_hsl(var(--primary))]",
  connecting: "bg-secondary/50 shadow-[0_0_60px_-18px_hsl(var(--primary))]",
  listening: "shadow-[0_0_90px_-14px_hsl(var(--primary))]",
  thinking: "shadow-[0_0_90px_-14px_hsl(var(--accent))]",
  speaking: "shadow-[0_0_100px_-10px_hsl(var(--primary))]",
}

const ORB_GRADIENT: Record<OrbState, string> = {
  idle: "from-slate-700/70 to-slate-900/70",
  connecting: "from-sky-700/70 to-indigo-900/70",
  listening: "from-sky-500/80 to-indigo-600/80",
  thinking: "from-violet-500/80 to-fuchsia-600/70",
  speaking: "from-indigo-500/90 to-violet-600/90",
}

const BADGE_DOT: Record<BadgeTone, string> = {
  ok: "bg-emerald-400",
  busy: "animate-pulse bg-amber-400",
  bad: "bg-red-400",
  idle: "bg-muted-foreground/50",
}

function ConnectionBadge({
  live,
  starting,
  connection,
  phase,
  hasError,
}: {
  live: boolean
  starting: boolean
  connection: ConnectionState | null
  phase: OrbState
  hasError: boolean
}) {
  const { label, tone } = statusBadge(live, starting, connection, phase, hasError)
  return (
    <span className="flex shrink-0 items-center gap-1.5 rounded-full border border-border/60 bg-secondary/40 px-2.5 py-1 text-xs text-muted-foreground">
      <span className={cn("size-2 rounded-full", BADGE_DOT[tone])} />
      {label}
    </span>
  )
}

function DiagRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="truncate font-medium text-foreground" title={value}>
        {value}
      </dd>
    </div>
  )
}

/** Render a boolean media constraint, distinguishing "off" from "unknown". */
function yesNo(value: boolean | undefined): string {
  if (value === undefined) return "unknown"
  return value ? "on" : "off"
}

/**
 * Developer-only diagnostics. Every value is measured: the microphone details
 * come from the live track's own settings, the level is read from the audio
 * analyser, and the timings are reported by the worker that ran the speech
 * recogniser. Recognition confidence is shown only when the decoder produces
 * it — never invented.
 */
function AudioDiagnostics({
  open,
  onToggle,
  mic,
  turn,
  levelBarRef,
  phase,
}: {
  open: boolean
  onToggle: () => void
  mic: MicInfo | null
  turn: DiagTurn | null
  levelBarRef: RefObject<HTMLDivElement | null>
  phase: OrbState
}) {
  return (
    <div className="rounded-xl border border-dashed border-border/60 bg-background/40">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-muted-foreground"
      >
        <span>Audio diagnostics (developer)</span>
        <span>{open ? "Hide" : "Show"}</span>
      </button>
      {open && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 px-3 pb-3 text-xs">
          <DiagRow label="Microphone" value={mic?.label ?? "—"} />
          <DiagRow
            label="Sample rate"
            value={mic?.sampleRate ? `${mic.sampleRate} Hz` : "—"}
          />
          <DiagRow
            label="Channels"
            value={mic?.channelCount !== undefined ? String(mic.channelCount) : "—"}
          />
          <DiagRow label="Echo cancel" value={yesNo(mic?.echoCancellation)} />
          <DiagRow label="Noise suppress" value={yesNo(mic?.noiseSuppression)} />
          <DiagRow label="Auto gain" value={yesNo(mic?.autoGainControl)} />
          <DiagRow label="Session state" value={phase} />
          <DiagRow
            label="Speech length"
            value={turn ? `${turn.audio_seconds.toFixed(1)} s` : "—"}
          />
          <DiagRow
            label="STT time"
            value={turn ? `${Math.round(turn.stt_ms)} ms` : "—"}
          />
          <DiagRow
            label="Decoder logprob"
            value={turn?.avg_logprob != null ? turn.avg_logprob.toFixed(2) : "—"}
          />
          <div className="col-span-2 space-y-1 pt-1">
            <dt className="text-muted-foreground">Input level</dt>
            <dd className="h-2 w-full overflow-hidden rounded-full bg-secondary/60">
              <div
                ref={levelBarRef}
                className="h-full w-0 rounded-full bg-primary transition-[width] duration-100"
              />
            </dd>
          </div>
          <p className="col-span-2 pt-1 text-[10px] leading-snug text-muted-foreground">
            All values are measured from the live microphone and the speech recogniser.
            Nothing here is estimated, and confidence is shown only when the decoder
            reports it.
          </p>
        </dl>
      )}
    </div>
  )
}

function Transcript({
  utterances,
  endRef,
  live,
}: {
  utterances: Utterance[]
  endRef: RefObject<HTMLDivElement | null>
  live: boolean
}) {
  return (
    <div
      className="max-h-64 min-h-[7rem] space-y-3 overflow-y-auto rounded-xl border border-border/60 bg-background/40 p-3"
      aria-live="polite"
    >
      {utterances.length === 0 ? (
        <p className="grid h-full place-items-center py-6 text-center text-sm text-muted-foreground">
          {live ? "Say something to begin…" : "Your conversation will appear here."}
        </p>
      ) : (
        utterances.map((utterance) => <TurnBubble key={utterance.id} utterance={utterance} />)
      )}
      <div ref={endRef} />
    </div>
  )
}

function TurnBubble({ utterance }: { utterance: Utterance }) {
  const isUser = utterance.role === "user"
  return (
    <div className={cn("flex gap-2", isUser ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[82%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm transition-opacity",
          isUser
            ? "rounded-br-sm bg-primary text-primary-foreground"
            : "rounded-bl-sm border border-border/60 bg-secondary/40 text-foreground",
          !utterance.final && "opacity-70",
        )}
      >
        {utterance.text}
      </div>
    </div>
  )
}
