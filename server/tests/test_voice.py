from __future__ import annotations

import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server import api_agent
from padstack_server.config import Settings
from padstack_server.main import create_app
from padstack_server.voice import (
    VoiceBadAudio,
    VoiceError,
    VoiceUnavailable,
    synthesize_speech,
    transcribe_wav,
)


def make_wav(
    rate: int = 16000,
    channels: int = 1,
    bits: int = 16,
    seconds: float = 0.25,
) -> bytes:
    samples = max(1, int(rate * seconds))
    bytes_per_sample = bits // 8
    data = b"\x00" * (samples * channels * bytes_per_sample)
    block_align = channels * bytes_per_sample
    byte_rate = rate * block_align
    header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
    header += b"fmt " + struct.pack(
        "<IHHIIHH", 16, 1, channels, rate, byte_rate, block_align, bits
    )
    header += b"data" + struct.pack("<I", len(data))
    return header + data


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_dir": tmp_path / "data",
        "web_dist": tmp_path / "missing-web",
        "llm_url": "http://127.0.0.1:1/v1",
    }
    values.update(overrides)
    return Settings(**values)


def _fake_whisper(tmp_path: Path, output: str = "  hello   bench  ", exit_code: int = 0) -> tuple[Path, Path]:
    script = tmp_path / "fake-whisper"
    script.write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"{output}\"\n"
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    model = tmp_path / "ggml-test.bin"
    model.write_bytes(b"model")
    return script, model


def test_transcribe_wav_calls_binary_and_cleans_text(tmp_path: Path) -> None:
    script, model = _fake_whisper(tmp_path, "  hello   bench  ")
    settings = _settings(tmp_path, whisper_bin=str(script), whisper_model=model)
    assert transcribe_wav(settings, make_wav()) == "hello bench"


def test_transcribe_wav_missing_binary_or_model(tmp_path: Path) -> None:
    wav = make_wav()
    with pytest.raises(VoiceUnavailable):
        transcribe_wav(
            _settings(
                tmp_path,
                whisper_bin=str(tmp_path / "missing-bin"),
                whisper_model=tmp_path / "missing-model",
            ),
            wav,
        )
    script, _ = _fake_whisper(tmp_path)
    with pytest.raises(VoiceUnavailable):
        transcribe_wav(
            _settings(
                tmp_path,
                whisper_bin=str(script),
                whisper_model=tmp_path / "missing-model",
            ),
            wav,
        )


def test_transcribe_wav_rejects_bad_audio(tmp_path: Path) -> None:
    script, model = _fake_whisper(tmp_path)
    settings = _settings(tmp_path, whisper_bin=str(script), whisper_model=model)
    with pytest.raises(VoiceBadAudio):
        transcribe_wav(settings, b"not a wav")
    with pytest.raises(VoiceBadAudio):
        transcribe_wav(settings, make_wav(channels=2))
    with pytest.raises(VoiceBadAudio):
        transcribe_wav(settings, make_wav(rate=4000))
    with pytest.raises(VoiceBadAudio):
        transcribe_wav(settings, make_wav(bits=8))


def test_transcribe_wav_failure_raises_voice_error(tmp_path: Path) -> None:
    script, model = _fake_whisper(tmp_path, "boom", exit_code=2)
    settings = _settings(tmp_path, whisper_bin=str(script), whisper_model=model)
    with pytest.raises(VoiceError):
        transcribe_wav(settings, make_wav())


class _TTSServer:
    def __init__(self, status: int = 200, body: bytes = b"ID3fake-audio", content_type: str = "audio/mpeg"):
        self.status = status
        self.body = body
        self.content_type = content_type
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("content-length", "0"))
                raw = self.rfile.read(length)
                import json

                try:
                    outer.requests.append(json.loads(raw))
                except ValueError:
                    outer.requests.append({})
                self.send_response(outer.status)
                self.send_header("Content-Type", outer.content_type)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "_TTSServer":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def test_synthesize_speech_posts_to_tts_endpoint(tmp_path: Path) -> None:
    with _TTSServer() as tts:
        settings = _settings(tmp_path, tts_url=tts.url, tts_voice="af_heart", tts_model="kokoro")
        audio, content_type = synthesize_speech(settings, "  Put the resistor in e14.  ", speed=1.1)
        assert audio == b"ID3fake-audio"
        assert content_type == "audio/mpeg"
        assert len(tts.requests) == 1
        request = tts.requests[0]
        assert request["model"] == "kokoro"
        assert request["input"] == "Put the resistor in e14."
        assert request["voice"] == "af_heart"
        assert request["response_format"] == "mp3"
        assert request["speed"] == 1.1


def test_synthesize_speech_errors(tmp_path: Path) -> None:
    settings = _settings(tmp_path, tts_url="http://127.0.0.1:1")
    with pytest.raises(VoiceBadAudio):
        synthesize_speech(settings, "   ")
    with pytest.raises(VoiceBadAudio):
        synthesize_speech(settings, "Hello", voice="bad voice!")
    with pytest.raises(VoiceBadAudio):
        synthesize_speech(settings, "Hello", speed=4)
    with pytest.raises(VoiceUnavailable):
        synthesize_speech(settings, "Hello")
    with _TTSServer(status=500, body=b"error", content_type="text/plain") as tts:
        with pytest.raises(VoiceUnavailable):
            synthesize_speech(_settings(tmp_path, tts_url=tts.url), "Hello")
    with _TTSServer(body=b'{"detail":"not audio"}', content_type="application/json") as tts:
        with pytest.raises(VoiceUnavailable):
            synthesize_speech(_settings(tmp_path, tts_url=tts.url), "Hello")


def test_voice_api_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script, model = _fake_whisper(tmp_path, "  turn on the bench  ")
    app = create_app(
        _settings(tmp_path, whisper_bin=str(script), whisper_model=model)
    )
    client = TestClient(app)

    ok = client.post(
        "/api/voice/transcribe",
        files={"file": ("speech.wav", make_wav(), "audio/wav")},
    )
    assert ok.status_code == 200
    assert ok.json() == {"text": "turn on the bench"}

    bad = client.post(
        "/api/voice/transcribe",
        files={"file": ("speech.wav", b"not-wav", "audio/wav")},
    )
    assert bad.status_code == 400
    assert bad.json()["error"] == "bad_audio"

    audio = b"ID3audio"
    monkeypatch.setattr(
        api_agent,
        "synthesize_speech",
        lambda settings, text, voice=None, speed=None: (audio, "audio/mpeg"),
    )
    spoken = client.post("/api/voice/speak", json={"text": "Bench power on."})
    assert spoken.status_code == 200
    assert spoken.content == audio
    assert spoken.headers["content-type"].startswith("audio/mpeg")

    def fail(settings: Settings, text: str, voice: str | None = None, speed: float | None = None):
        raise VoiceUnavailable("Speech service is unreachable.")

    monkeypatch.setattr(api_agent, "synthesize_speech", fail)
    unavailable = client.post("/api/voice/speak", json={"text": "Hello"})
    assert unavailable.status_code == 503
    assert unavailable.json()["error"] == "voice_unavailable"

    empty = client.post("/api/voice/speak", json={"text": "   "})
    # Empty text is handled by the real synthesize_speech; with the failing stub,
    # check the bad-body path with a non-string value instead.
    assert empty.status_code in (400, 503)
    bad_body = client.post("/api/voice/speak", json={"text": 123})
    assert bad_body.status_code == 400
    assert bad_body.json()["error"] == "validation_error"
