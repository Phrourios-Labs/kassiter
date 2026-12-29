"""Local speech services for Padstack: whisper.cpp STT and Kokoro TTS."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

import httpx

from .config import Settings

MAX_WAV_BYTES = 25 * 1024 * 1024
MAX_SPEECH_CHARS = 2000
VOICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class VoiceError(RuntimeError):
    """Base error for speech calls."""


class VoiceUnavailable(VoiceError):
    """A local speech binary or service is missing or unreachable."""


class VoiceBadAudio(ValueError):
    """The uploaded audio is not acceptable for transcription."""


def _parse_wav_header(data: bytes) -> tuple[int, int, int]:
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise VoiceBadAudio("Upload a WAV file (RIFF/WAVE).")
    pos = 12
    channels = 0
    sample_rate = 0
    bits = 0
    found_fmt = False
    while pos + 8 <= len(data):
        chunk_id = data[pos : pos + 4]
        size = int.from_bytes(data[pos + 4 : pos + 8], "little")
        if chunk_id == b"fmt ":
            if size < 16 or pos + 8 + 16 > len(data):
                raise VoiceBadAudio("The WAV format chunk is incomplete.")
            fmt = int.from_bytes(data[pos + 8 : pos + 10], "little")
            channels = int.from_bytes(data[pos + 10 : pos + 12], "little")
            sample_rate = int.from_bytes(data[pos + 12 : pos + 16], "little")
            bits = int.from_bytes(data[pos + 22 : pos + 24], "little")
            if fmt not in (1, 3):
                raise VoiceBadAudio("Only PCM or float WAV audio is accepted.")
            found_fmt = True
            break
        pos += 8 + size + (size & 1)
    if not found_fmt:
        raise VoiceBadAudio("The WAV file has no format chunk.")
    if channels != 1:
        raise VoiceBadAudio("Record mono audio. The WAV must have one channel.")
    if not (8000 <= sample_rate <= 48000):
        raise VoiceBadAudio("The WAV sample rate must be 8 kHz to 48 kHz.")
    if bits not in (16, 24, 32):
        raise VoiceBadAudio("The WAV bit depth must be 16, 24 or 32 bit.")
    return sample_rate, channels, bits


def transcribe_wav(settings: Settings, data: bytes) -> str:
    """Transcribe a mono WAV with local whisper-cli (CPU only)."""
    if not data:
        raise VoiceBadAudio("No audio was uploaded.")
    if len(data) > MAX_WAV_BYTES:
        raise VoiceBadAudio("Audio is too large for transcription.")
    _parse_wav_header(data)

    binary = Path(settings.whisper_bin)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise VoiceUnavailable("whisper-cli is not installed at the configured path.")
    model = Path(settings.whisper_model).expanduser()
    if not model.is_file():
        raise VoiceUnavailable(
            f"Whisper model not found at {model}. Set PADSTACK_WHISPER_MODEL."
        )

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            handle.write(data)
            tmp_path = handle.name
        command = [
            str(binary),
            "-m",
            str(model),
            "-f",
            tmp_path,
            "-nt",
            "-np",
            "-l",
            "en",
            "-ng",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise VoiceUnavailable("Transcription timed out.") from exc
        except OSError as exc:
            raise VoiceUnavailable("Could not start whisper-cli.") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip().splitlines()
            hint = detail[-1][:160] if detail else f"exit code {completed.returncode}"
            raise VoiceError(f"whisper-cli failed: {hint}")
        text = " ".join((completed.stdout or "").split())
        return text
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def synthesize_speech(
    settings: Settings,
    text: str,
    voice: str | None = None,
    speed: float | None = None,
) -> tuple[bytes, str]:
    """Generate speech audio from the configured Kokoro endpoint."""
    cleaned = " ".join(str(text).split())
    if not cleaned:
        raise VoiceBadAudio("Speak text is empty.")
    if len(cleaned) > MAX_SPEECH_CHARS:
        raise VoiceBadAudio(f"Speak text must be at most {MAX_SPEECH_CHARS} characters.")
    chosen_voice = voice or settings.tts_voice
    if not isinstance(chosen_voice, str) or not VOICE_RE.match(chosen_voice):
        raise VoiceBadAudio("Invalid voice name.")
    speed_value = 1.0 if speed is None else float(speed)
    if not (0.5 <= speed_value <= 2.0):
        raise VoiceBadAudio("Speed must be between 0.5 and 2.0.")

    url = settings.tts_url.rstrip("/") + "/v1/audio/speech"
    payload = {
        "model": settings.tts_model,
        "input": cleaned,
        "voice": chosen_voice,
        "response_format": "mp3",
        "speed": speed_value,
    }
    timeout = httpx.Timeout(120.0, connect=5.0)
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise VoiceUnavailable(
            f"Speech service is unreachable at {settings.tts_url} ({exc.__class__.__name__})."
        ) from exc
    if response.status_code >= 400:
        raise VoiceUnavailable(f"Speech service returned HTTP {response.status_code}.")
    content = response.content
    if not content:
        raise VoiceUnavailable("Speech service returned empty audio.")
    content_type = (response.headers.get("content-type") or "audio/mpeg").split(";")[0].strip()
    if not content_type.startswith("audio/"):
        raise VoiceUnavailable("Speech service returned a non-audio response.")
    return content, content_type
