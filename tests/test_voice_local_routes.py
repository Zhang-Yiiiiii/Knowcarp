"""Tests for the offline local voice link (whisper.cpp + piper)."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_local_voice_client
from app.config import Settings
from app.llm.voice_client import (
    FakeVoiceClient,
    LocalVoiceClient,
    RunResult,
    VoiceConfigError,
    _chunks_to_wav,
    build_local_voice_client,
)
from app.main import create_app


@pytest.fixture
def fake_client() -> FakeVoiceClient:
    return FakeVoiceClient(transcript="食堂几点关门", audio=b"RIFF-FAKE-WAV")


@pytest.fixture
def client(fake_client: FakeVoiceClient) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_local_voice_client] = lambda: fake_client
    return TestClient(app)


def test_local_transcribe_returns_text(
    client: TestClient, fake_client: FakeVoiceClient
) -> None:
    response = client.post(
        "/voice/local/transcribe",
        files={"file": ("clip.webm", b"audio-bytes", "audio/webm")},
    )

    assert response.status_code == 200
    assert response.json() == {"text": "食堂几点关门"}
    assert fake_client.transcribe_calls == [
        {"audio": b"audio-bytes", "filename": "clip.webm"}
    ]


def test_local_transcribe_rejects_empty_audio(client: TestClient) -> None:
    response = client.post(
        "/voice/local/transcribe",
        files={"file": ("clip.webm", b"", "audio/webm")},
    )

    assert response.status_code == 422


def test_local_speech_returns_wav_bytes(
    client: TestClient, fake_client: FakeVoiceClient
) -> None:
    response = client.post("/voice/local/speech", json={"text": "你好"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == b"RIFF-FAKE-WAV"
    assert fake_client.synthesize_calls == [{"text": "你好", "voice": None}]


def test_local_speech_rejects_empty_text(client: TestClient) -> None:
    response = client.post("/voice/local/speech", json={"text": "  "})

    assert response.status_code == 422


# ---------- build_local_voice_client 配置校验 ----------


def _configured_settings() -> Settings:
    config = Settings(_env_file=None)
    object.__setattr__(config, "whisper_cpp_bin", "whisper-cli")
    object.__setattr__(config, "whisper_cpp_model", "ggml-base.bin")
    object.__setattr__(config, "piper_model", "zh.onnx")
    return config


def test_build_local_voice_client_requires_whisper_config() -> None:
    config = _configured_settings()
    object.__setattr__(config, "whisper_cpp_bin", None)

    with pytest.raises(VoiceConfigError):
        build_local_voice_client(config)


def test_build_local_voice_client_requires_piper_config() -> None:
    config = _configured_settings()
    object.__setattr__(config, "piper_model", None)

    with pytest.raises(VoiceConfigError):
        build_local_voice_client(config)


def test_build_local_voice_client_constructs_when_configured() -> None:
    # piper_synth 注入避免真实加载 onnx 模型
    client = build_local_voice_client(
        _configured_settings(), piper_synth=lambda text: b"RIFF...WAVE"
    )
    assert isinstance(client, LocalVoiceClient)


# ---------- LocalVoiceClient 编排（注入 fake runner / piper_synth） ----------


def test_local_client_transcribe_converts_then_runs_whisper() -> None:
    commands: list[list[str]] = []

    def runner(cmd, stdin=None):  # noqa: ARG001
        commands.append(cmd)
        if "ffmpeg" in cmd[0]:
            return RunResult(returncode=0, stdout=b"")
        # whisper.cpp 把转写文本打到 stdout
        return RunResult(returncode=0, stdout="图书馆几点关门\n".encode("utf-8"))

    client = LocalVoiceClient(
        whisper_bin="whisper-cli",
        whisper_model="ggml-base.bin",
        language="zh",
        piper_model="zh.onnx",
        ffmpeg_bin="ffmpeg",
        runner=runner,
    )

    text = client.transcribe(audio=b"webm-bytes", filename="clip.webm")

    assert text == "图书馆几点关门"
    # 先 ffmpeg 转码，再跑 whisper.cpp
    assert any("ffmpeg" in c[0] for c in commands)
    assert any("whisper-cli" in c[0] for c in commands)


def test_local_client_synthesize_uses_piper_synth() -> None:
    captured: dict = {}

    def piper_synth(text: str) -> bytes:
        captured["text"] = text
        return b"RIFF1234WAVEfake"

    client = LocalVoiceClient(
        whisper_bin="whisper-cli",
        whisper_model="ggml-base.bin",
        language="zh",
        piper_model="zh.onnx",
        ffmpeg_bin="ffmpeg",
        piper_synth=piper_synth,
    )

    wav = client.synthesize(text="你好世界")

    assert wav.startswith(b"RIFF")
    assert captured["text"] == "你好世界"


class _FakeChunk:
    def __init__(self, pcm: bytes) -> None:
        self.audio_int16_bytes = pcm
        self.sample_rate = 22050
        self.sample_channels = 1
        self.sample_width = 2


def test_chunks_to_wav_builds_valid_header() -> None:
    wav = _chunks_to_wav([_FakeChunk(b"\x01\x02" * 100), _FakeChunk(b"\x03\x04" * 50)])
    assert wav.startswith(b"RIFF")
    assert b"WAVE" in wav[:16]
    # 帧数据 = 两段 PCM 之和（150 个 16bit 采样 = 300 字节）
    import wave as _wave, io as _io

    with _wave.open(_io.BytesIO(wav)) as r:
        assert r.getnchannels() == 1
        assert r.getframerate() == 22050
        assert r.getnframes() == 150


def test_chunks_to_wav_handles_empty() -> None:
    wav = _chunks_to_wav([])
    assert wav.startswith(b"RIFF")  # 合法空 WAV，不报 channels 错
