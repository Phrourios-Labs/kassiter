import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { speakText, transcribeAudio } from '../api';
import { captureVideoFrame, encodeWav16k } from '../media';
import { useProject } from '../state/project';
import { CameraIcon, MicIcon } from './Icons';
import '../agent.css';

function errorText(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function cleanSpeechText(text: string): string {
  return text
    .replace(/^```.*$/gm, ' ')
    .replace(/```/g, ' ')
    .replace(/`/g, '')
    .replace(/^\s{0,3}#{1,6}\s*/gm, '')
    .replace(/\*\*|__/g, '')
    .replace(/\*([^*\n]+)\*/g, '$1')
    .replace(/^\s*[-*+]\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function countOps(ops: ReadonlyArray<{ op: string }>): Array<[string, number]> {
  const counts = new Map<string, number>();
  for (const item of ops) counts.set(item.op, (counts.get(item.op) ?? 0) + 1);
  return Array.from(counts.entries());
}

export function AgentPanel() {
  const project = useProject((state) => state.project);
  const messages = useProject((state) => state.messages);
  const agentPending = useProject((state) => state.agentPending);
  const agentError = useProject((state) => state.agentError);
  const frameRequest = useProject((state) => state.frameRequest);
  const proposePatch = useProject((state) => state.proposePatch);
  const sendAgentMessage = useProject((state) => state.sendAgentMessage);
  const resumeAgentWithFrame = useProject((state) => state.resumeAgentWithFrame);
  const applyProposedPatch = useProject((state) => state.applyProposedPatch);
  const dismissProposedPatch = useProject((state) => state.dismissProposedPatch);

  const [input, setInput] = useState('');
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [cameraBusy, setCameraBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [speakEnabled, setSpeakEnabled] = useState(true);
  const [speaking, setSpeaking] = useState(false);

  const transcriptRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const recordingStreamRef = useRef<MediaStream | null>(null);
  const pointerCleanupRef = useRef<(() => void) | null>(null);
  const pointerDownRef = useRef(false);
  const recordSeqRef = useRef(0);
  const frameHandledRef = useRef<object | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const speechAbortRef = useRef<AbortController | null>(null);
  const speechUrlRef = useRef<string | null>(null);
  const speakEnabledRef = useRef(true);
  const mountedRef = useRef(true);

  const stopSpeaking = useCallback(() => {
    const controller = speechAbortRef.current;
    speechAbortRef.current = null;
    if (controller) controller.abort();

    const audio = audioRef.current;
    audioRef.current = null;
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      try {
        audio.pause();
      } catch {
        // Ignore pause errors.
      }
      audio.removeAttribute('src');
      try {
        audio.load();
      } catch {
        // Ignore load errors.
      }
    }

    if (speechUrlRef.current) {
      URL.revokeObjectURL(speechUrlRef.current);
      speechUrlRef.current = null;
    }
    setSpeaking(false);
  }, []);

  const speakReply = useCallback(
    async (raw: string) => {
      if (!speakEnabledRef.current) return;
      const cleaned = cleanSpeechText(raw);
      if (!cleaned) return;

      stopSpeaking();
      setVoiceNote(null);
      const controller = new AbortController();
      speechAbortRef.current = controller;
      try {
        const blob = await speakText(cleaned, { signal: controller.signal });
        if (controller.signal.aborted || speechAbortRef.current !== controller) return;
        if (!blob || blob.size === 0) return;

        const url = URL.createObjectURL(blob);
        speechUrlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        setSpeaking(true);

        audio.onended = () => {
          if (audioRef.current === audio) {
            audioRef.current = null;
            setSpeaking(false);
          }
          if (speechUrlRef.current === url) {
            URL.revokeObjectURL(url);
            speechUrlRef.current = null;
          }
        };
        audio.onerror = () => {
          if (audioRef.current === audio) {
            audioRef.current = null;
            setSpeaking(false);
          }
          if (speechUrlRef.current === url) {
            URL.revokeObjectURL(url);
            speechUrlRef.current = null;
          }
          setVoiceNote('Could not play the spoken reply.');
        };

        try {
          await audio.play();
        } catch (error) {
          if (controller.signal.aborted) return;
          if (audioRef.current === audio) {
            audioRef.current = null;
            setSpeaking(false);
          }
          if (speechUrlRef.current === url) {
            URL.revokeObjectURL(url);
            speechUrlRef.current = null;
          }
          setVoiceNote(errorText(error, 'Could not play the reply.'));
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === 'AbortError') return;
        setVoiceNote(errorText(error, 'Speech failed.'));
      } finally {
        if (speechAbortRef.current === controller) speechAbortRef.current = null;
      }
    },
    [stopSpeaking],
  );

  const runAgent = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      const res = await sendAgentMessage(trimmed);
      if (res && speakEnabledRef.current) {
        void speakReply(res.reply);
      }
    },
    [sendAgentMessage, speakReply],
  );

  const stopCamera = useCallback(() => {
    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
    }
    const video = videoRef.current;
    if (video) {
      video.pause();
      video.srcObject = null;
    }
    setCameraOn(false);
  }, []);

  const startCamera = useCallback(async (): Promise<boolean> => {
    if (streamRef.current) return true;
    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== 'function'
    ) {
      setCameraError('Camera is not available in this browser.');
      return false;
    }
    setCameraError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } },
        audio: false,
      });
      if (!mountedRef.current) {
        for (const track of stream.getTracks()) track.stop();
        return false;
      }
      if (streamRef.current) {
        for (const track of stream.getTracks()) track.stop();
        return true;
      }
      streamRef.current = stream;
      setCameraOn(true);
      const video = videoRef.current;
      if (video) {
        video.muted = true;
        video.playsInline = true;
        video.srcObject = stream;
        try {
          await video.play();
        } catch (error) {
          if (streamRef.current === stream) {
            streamRef.current = null;
            for (const track of stream.getTracks()) track.stop();
            video.srcObject = null;
            setCameraOn(false);
            if (mountedRef.current) {
              setCameraError(errorText(error, 'Could not show the camera preview.'));
            }
          }
          return false;
        }
      }
      return true;
    } catch (error) {
      if (mountedRef.current) setCameraError(errorText(error, 'Could not start the camera.'));
      setCameraOn(false);
      return false;
    }
  }, []);

  const waitForVideoReady = useCallback(async (): Promise<HTMLVideoElement> => {
    const started = Date.now();
    while (Date.now() - started <= 2000) {
      const video = videoRef.current;
      if (
        video &&
        streamRef.current &&
        video.videoWidth > 0 &&
        video.videoHeight > 0 &&
        video.readyState >= 2
      ) {
        return video;
      }
      await new Promise<void>((resolve) => {
        window.setTimeout(resolve, 50);
      });
    }
    throw new Error('Camera is not ready.');
  }, []);

  const captureFrameAndResume = useCallback(async () => {
    setCameraError(null);
    setCameraBusy(true);
    try {
      if (!streamRef.current) {
        const ok = await startCamera();
        if (!ok) return;
      }
      const video = await waitForVideoReady();
      const image = captureVideoFrame(video, 1024);
      const res = await resumeAgentWithFrame(image);
      if (res && speakEnabledRef.current) {
        void speakReply(res.reply);
      }
    } catch (error) {
      setCameraError(errorText(error, 'Could not send the camera frame.'));
    } finally {
      setCameraBusy(false);
    }
  }, [resumeAgentWithFrame, speakReply, startCamera, waitForVideoReady]);

  const cancelRecording = useCallback(() => {
    pointerDownRef.current = false;
    recordSeqRef.current += 1;
    const cleanup = pointerCleanupRef.current;
    pointerCleanupRef.current = null;
    if (cleanup) cleanup();

    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder) {
      recorder.ondataavailable = null;
      recorder.onerror = null;
      recorder.onstop = null;
      if (recorder.state !== 'inactive') {
        try {
          recorder.stop();
        } catch {
          // Ignore stop errors.
        }
      }
    }

    const stream = recordingStreamRef.current;
    recordingStreamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
    }
    setListening(false);
  }, []);

  const finishRecording = useCallback(() => {
    pointerDownRef.current = false;
    const cleanup = pointerCleanupRef.current;
    pointerCleanupRef.current = null;
    if (cleanup) cleanup();

    const recorder = recorderRef.current;
    if (!recorder) {
      setListening(false);
      return;
    }
    if (recorder.state === 'inactive') {
      setListening(false);
      return;
    }
    try {
      recorder.stop();
    } catch {
      recorderRef.current = null;
      const stream = recordingStreamRef.current;
      recordingStreamRef.current = null;
      if (stream) {
        for (const track of stream.getTracks()) track.stop();
      }
    }
    setListening(false);
  }, []);

  const transcribeBlob = useCallback(
    async (recorded: Blob) => {
      setTranscribing(true);
      setVoiceError(null);
      try {
        const wav = await encodeWav16k(recorded);
        const text = (await transcribeAudio(wav)).trim();
        if (!mountedRef.current) return;
        if (text) {
          setInput(text);
          void runAgent(text);
        } else {
          setVoiceError('No speech was recognized. Try again.');
        }
      } catch (error) {
        if (mountedRef.current) {
          setVoiceError(errorText(error, 'Could not transcribe the recording.'));
        }
      } finally {
        if (mountedRef.current) setTranscribing(false);
      }
    },
    [runAgent],
  );

  const startListening = async () => {
    if (agentPending || transcribing || listening) return;
    setVoiceError(null);
    setListening(true);
    const seq = ++recordSeqRef.current;

    let stream: MediaStream;
    try {
      if (
        typeof navigator === 'undefined' ||
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== 'function'
      ) {
        throw new Error('Microphone is not available in this browser.');
      }
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      if (seq === recordSeqRef.current) {
        setListening(false);
        setVoiceError(errorText(error, 'Could not access the microphone.'));
      }
      return;
    }

    if (seq !== recordSeqRef.current || !pointerDownRef.current || !mountedRef.current) {
      for (const track of stream.getTracks()) track.stop();
      if (seq === recordSeqRef.current) setListening(false);
      return;
    }

    if (typeof MediaRecorder === 'undefined') {
      for (const track of stream.getTracks()) track.stop();
      setListening(false);
      setVoiceError('Recording is not supported in this browser.');
      return;
    }

    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream);
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      setListening(false);
      setVoiceError(errorText(error, 'Could not start recording.'));
      return;
    }

    const chunks: Blob[] = [];
    recordingStreamRef.current = stream;
    recorderRef.current = recorder;

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) chunks.push(event.data);
    };
    recorder.onerror = () => {
      if (recorderRef.current === recorder) recorderRef.current = null;
      const active = recordingStreamRef.current;
      recordingStreamRef.current = null;
      if (active) {
        for (const track of active.getTracks()) track.stop();
      }
      setListening(false);
      setVoiceError('Recording stopped with an error.');
    };
    recorder.onstop = () => {
      if (recorderRef.current !== recorder) return;
      recorderRef.current = null;
      const active = recordingStreamRef.current;
      recordingStreamRef.current = null;
      if (active) {
        for (const track of active.getTracks()) track.stop();
      }
      setListening(false);
      const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
      if (blob.size === 0) {
        setVoiceError('No audio was recorded.');
        return;
      }
      void transcribeBlob(blob);
    };

    try {
      recorder.start();
    } catch (error) {
      recordingStreamRef.current = null;
      recorderRef.current = null;
      for (const track of stream.getTracks()) track.stop();
      setListening(false);
      setVoiceError(errorText(error, 'Could not start recording.'));
    }
  };

  const handleTalkPointerDown = (event: ReactPointerEvent<HTMLButtonElement>) => {
    if (agentPending || transcribing || listening) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    event.preventDefault();
    cancelRecording();
    pointerDownRef.current = true;
    const onUp = () => {
      finishRecording();
    };
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
    pointerCleanupRef.current = () => {
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    void startListening();
  };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cancelRecording();
      stopCamera();
      stopSpeaking();
    };
  }, [cancelRecording, stopCamera, stopSpeaking]);

  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, agentPending]);

  useEffect(() => {
    if (!frameRequest) {
      frameHandledRef.current = null;
      return;
    }
    if (!cameraOn || agentPending || cameraBusy) return;
    if (frameHandledRef.current === frameRequest) return;
    frameHandledRef.current = frameRequest;
    void captureFrameAndResume();
  }, [frameRequest, cameraOn, agentPending, cameraBusy, captureFrameAndResume]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (agentPending) return;
    const text = input.trim();
    if (!text) return;
    setInput('');
    void runAgent(text);
  };

  const handleSeeBench = async () => {
    if (agentPending || cameraBusy) return;
    setCameraError(null);
    setCameraBusy(true);
    try {
      if (!streamRef.current) {
        const ok = await startCamera();
        if (!ok) return;
      }
      const video = await waitForVideoReady();
      const image = captureVideoFrame(video, 1024);
      const res = await sendAgentMessage(
        'Look at my bench and tell me what you see. Point at any parts or holes that matter.',
        { image },
      );
      if (res && speakEnabledRef.current) {
        void speakReply(res.reply);
      }
    } catch (error) {
      setCameraError(errorText(error, 'Could not take a camera frame.'));
    } finally {
      setCameraBusy(false);
    }
  };

  const handleSendFrame = () => {
    if (!frameRequest || agentPending || cameraBusy) return;
    frameHandledRef.current = frameRequest;
    void captureFrameAndResume();
  };

  const quickPrompts: Array<{ label: string; text: string }> = [];
  if (project?.mode === 'learn') {
    quickPrompts.push({
      label: 'Hint',
      text: 'Give me a hint for the current step. Ask a guiding question first and do not give the full answer.',
    });
  }
  if (project?.mode === 'lab') {
    quickPrompts.push({
      label: 'Check circuit',
      text: 'Check my circuit and tell me any electrical problems or next steps.',
    });
  }
  quickPrompts.push({
    label: 'What next?',
    text: 'What should I do next on this bench? Point at the exact part or hole.',
  });

  const patchOps = proposePatch ? countOps(proposePatch.ops) : [];

  return (
    <section className="agent-panel">
      <div className="agent-head">
        <div className="agent-title">Local agent</div>
        <div className="agent-head-tools">
          <label className="agent-check">
            <input
              type="checkbox"
              checked={speakEnabled}
              onChange={(event) => {
                const checked = event.target.checked;
                speakEnabledRef.current = checked;
                setSpeakEnabled(checked);
                if (!checked) stopSpeaking();
              }}
            />
            <span>Speak replies</span>
          </label>
          {speaking ? (
            <span className="agent-speaking" role="status">
              Speaking…
            </span>
          ) : null}
        </div>
      </div>

      <div className="agent-transcript" ref={transcriptRef}>
        {messages.length === 0 && !agentPending ? (
          <p className="agent-empty">Ask the local agent about this circuit or your bench.</p>
        ) : null}
        {messages.map((message, index) => (
          <div
            key={`${message.created_at}-${message.role}-${index}`}
            className={`agent-msg agent-msg-${message.role}`}
          >
            <div className="agent-msg-role">{message.role === 'user' ? 'You' : 'Agent'}</div>
            <div className="agent-msg-body">{message.content}</div>
          </div>
        ))}
        {agentPending ? (
          <div className="agent-thinking" role="status">
            Thinking locally…
          </div>
        ) : null}
      </div>

      {agentError ? (
        <div className="agent-error" role="alert">
          {agentError}
        </div>
      ) : null}

      {frameRequest ? (
        <div className="agent-frame">
          <div className="agent-frame-title">The agent wants a camera frame.</div>
          {frameRequest.reason ? (
            <p className="agent-frame-reason">{frameRequest.reason}</p>
          ) : null}
          <div className="agent-row">
            {!cameraOn ? (
              <button
                type="button"
                className="agent-button"
                onClick={() => {
                  void startCamera();
                }}
                disabled={cameraBusy}
              >
                Turn on camera
              </button>
            ) : null}
            <button
              type="button"
              className="agent-button agent-button-primary"
              onClick={handleSendFrame}
              disabled={agentPending || cameraBusy}
            >
              Send frame
            </button>
            {cameraBusy ? (
              <span className="agent-status" role="status">
                Capturing frame…
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      {proposePatch ? (
        <div className="agent-card agent-patch">
          <div className="agent-card-title">Proposed change</div>
          <p className="agent-patch-summary">{proposePatch.summary}</p>
          <ul className="agent-patch-ops">
            {patchOps.map(([op, count]) => (
              <li key={op}>
                <code>{op}</code>
                {count > 1 ? ` ×${count}` : ''}
              </li>
            ))}
          </ul>
          <p className="agent-note">Nothing changes until you apply.</p>
          <div className="agent-row">
            <button
              type="button"
              className="agent-button agent-button-primary"
              onClick={applyProposedPatch}
            >
              Apply
            </button>
            <button type="button" className="agent-button" onClick={dismissProposedPatch}>
              Dismiss
            </button>
          </div>
        </div>
      ) : null}

      <div className="agent-quick">
        {quickPrompts.map((prompt) => (
          <button
            key={prompt.label}
            type="button"
            className="agent-button"
            disabled={agentPending || !project}
            onClick={() => {
              void runAgent(prompt.text);
            }}
          >
            {prompt.label}
          </button>
        ))}
      </div>

      <form className="agent-compose" onSubmit={handleSubmit}>
        <textarea
          className="agent-input"
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask about your circuit or bench"
          rows={2}
          aria-label="Message to the local agent"
        />
        <button
          type="submit"
          className="agent-button agent-button-primary agent-send"
          disabled={agentPending || input.trim().length === 0}
        >
          Send
        </button>
      </form>

      <div className="agent-voice">
        <div className="agent-row">
          <button
            type="button"
            className={`agent-button agent-talk${listening ? ' agent-talk-live' : ''}`}
            onPointerDown={handleTalkPointerDown}
            onContextMenu={(event) => event.preventDefault()}
            disabled={agentPending || transcribing}
            aria-pressed={listening}
          >
            <MicIcon size={15} />
            <span>Hold to talk</span>
          </button>
          {listening ? (
            <span className="agent-live" role="status">
              <span className="agent-live-dot" aria-hidden="true" />
              <span>LIVE mic · listening</span>
            </span>
          ) : null}
          {transcribing ? (
            <span className="agent-status" role="status">
              Transcribing…
            </span>
          ) : null}
        </div>
        {voiceError ? (
          <div className="agent-error" role="alert">
            {voiceError}
          </div>
        ) : null}
        {voiceNote ? (
          <div className="agent-note-line" role="status">
            {voiceNote}
          </div>
        ) : null}
      </div>

      <div className="agent-camera">
        <div className="agent-row">
          {cameraOn ? (
            <button type="button" className="agent-button" onClick={stopCamera}>
              Stop camera
            </button>
          ) : (
            <button
              type="button"
              className="agent-button"
              onClick={() => {
                void startCamera();
              }}
              disabled={cameraBusy}
            >
              Start camera
            </button>
          )}
          <button
            type="button"
            className="agent-button agent-button-primary"
            onClick={() => {
              void handleSeeBench();
            }}
            disabled={agentPending || cameraBusy}
          >
            <CameraIcon size={15} />
            <span>See bench</span>
          </button>
        </div>
        {cameraOn ? (
          <div className="agent-live-row">
            <span className="agent-live" role="status">
              <span className="agent-live-dot" aria-hidden="true" />
              <span>LIVE camera</span>
            </span>
          </div>
        ) : null}
        <div className={`agent-video-wrap${cameraOn ? '' : ' agent-video-wrap-hidden'}`}>
          <video ref={videoRef} className="agent-video" muted playsInline autoPlay />
        </div>
        {cameraError ? (
          <div className="agent-error" role="alert">
            {cameraError}
          </div>
        ) : null}
      </div>
    </section>
  );
}
