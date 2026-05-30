"""Tests for voice (speech-to-text / text-to-speech) HTTP routes."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_voice_client
from app.config import Settings
from app.llm.voice_client import (
    FakeVoiceClient,
    VoiceConfigError,
    build_voice_client,
)
from app.main import create_app


@pytest.fixture
def fake_client() -> FakeVoiceClient:
    return FakeVoiceClient(transcript="图书馆几点关门", audio=b"FAKE-MP3-BYTES")


@pytest.fixture
def client(fake_client: FakeVoiceClient) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_voice_client] = lambda: fake_client
    return TestClient(app)


def test_transcribe_returns_text(client: TestClient, fake_client: FakeVoiceClient) -> None:
    """上传音频片段返回转写文本，并把音频透传给底层 client。"""

    response = client.post(
        "/voice/transcribe",
        files={"file": ("clip.webm", b"audio-binary-data", "audio/webm")},
    )

    assert response.status_code == 200
    assert response.json() == {"text": "图书馆几点关门"}
    assert fake_client.transcribe_calls == [
        {"audio": b"audio-binary-data", "filename": "clip.webm"}
    ]


def test_transcribe_rejects_empty_audio(client: TestClient) -> None:
    """空音频返回 422，不调用底层 client。"""

    response = client.post(
        "/voice/transcribe",
        files={"file": ("clip.webm", b"", "audio/webm")},
    )

    assert response.status_code == 422


def test_speech_returns_audio_bytes(client: TestClient, fake_client: FakeVoiceClient) -> None:
    """合成接口返回 audio/mpeg 二进制，并把文本透传给底层 client。"""

    response = client.post("/voice/speech", json={"text": "图书馆开放到 22:00。"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == b"FAKE-MP3-BYTES"
    assert fake_client.synthesize_calls == [
        {"text": "图书馆开放到 22:00。", "voice": None}
    ]


def test_speech_passes_voice_override(client: TestClient, fake_client: FakeVoiceClient) -> None:
    """请求体里的 voice 会透传给底层 client。"""

    response = client.post(
        "/voice/speech", json={"text": "你好", "voice": "nova"}
    )

    assert response.status_code == 200
    assert fake_client.synthesize_calls[-1]["voice"] == "nova"


def test_speech_rejects_empty_text(client: TestClient) -> None:
    """空文本返回 422（pydantic 校验）。"""

    response = client.post("/voice/speech", json={"text": "   "})

    assert response.status_code == 422


def test_build_voice_client_raises_without_credentials() -> None:
    """既没配 VOICE_* 也没配 LLM_* 凭据时，构造抛 VoiceConfigError。"""

    config = Settings(_env_file=None)
    # 确保测试环境没有继承到任何凭据
    object.__setattr__(config, "voice_api_key", None)
    object.__setattr__(config, "llm_api_key", None)

    with pytest.raises(VoiceConfigError):
        build_voice_client(config)


def test_build_voice_client_falls_back_to_llm_credentials() -> None:
    """未单独配 VOICE_API_KEY 时回退到 LLM_API_KEY。"""

    config = Settings(_env_file=None)
    object.__setattr__(config, "voice_api_key", None)
    object.__setattr__(config, "llm_api_key", "llm-key")

    captured: dict = {}

    def factory(api_key, base_url, timeout):  # noqa: ARG001
        captured["api_key"] = api_key
        return object()

    client = build_voice_client(config, client_factory=factory)

    assert client is not None
    assert captured["api_key"] == "llm-key"
