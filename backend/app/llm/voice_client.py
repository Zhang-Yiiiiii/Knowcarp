"""语音转写 / 合成的统一客户端接口。

对话语音能力的「API 方案」走这里：前端把录好的音频片段或待朗读文本 POST 到
``/voice/*`` 端点，端点通过本模块代理到 OpenAI 兼容的 audio 接口
（``audio.transcriptions`` / ``audio.speech``），key 留在后端 ``.env``。

- 单测用 :class:`FakeVoiceClient` 注入确定性响应，不联网；
- 凭据缺失时构造抛 :class:`VoiceConfigError`，端点据此返回 503 友好提示。

注意：用户当前 LLM 用 DeepSeek，而 DeepSeek 没有 audio 接口，所以语音 API 走
独立的 ``VOICE_*`` 凭据（见 ``config.py``）；未单独配置时回退到 ``LLM_*``。
"""

from __future__ import annotations

import io
import subprocess
import tempfile
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class VoiceConfigError(RuntimeError):
    """语音引擎未配置（云端凭据缺失 / 离线二进制路径缺失）时抛出，端点据此返回 503。"""


class VoiceClient(ABC):
    """语音转写 / 合成的统一接口。"""

    @abstractmethod
    def transcribe(self, *, audio: bytes, filename: str) -> str:
        """把音频字节转写为文本。"""

    @abstractmethod
    def synthesize(self, *, text: str, voice: str | None = None) -> bytes:
        """把文本合成为音频字节（audio/mpeg）。"""


class OpenAIVoiceClient(VoiceClient):
    """直连 OpenAI 兼容 audio endpoint 的实现（生产路径）。

    所有可调参数注入构造函数，便于测试替换 fake openai client。
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str | None,
        stt_model: str,
        tts_model: str,
        tts_voice: str,
        timeout: float = 60.0,
        client_factory=None,
    ) -> None:
        if client_factory is None:
            from openai import OpenAI

            def _default_factory(api_key, base_url, timeout):
                kwargs = {"api_key": api_key, "timeout": timeout}
                if base_url:
                    kwargs["base_url"] = base_url
                return OpenAI(**kwargs)

            client_factory = _default_factory

        self._client = client_factory(api_key, base_url, timeout)
        self._stt_model = stt_model
        self._tts_model = tts_model
        self._tts_voice = tts_voice

    def transcribe(self, *, audio: bytes, filename: str) -> str:
        """调 ``audio.transcriptions.create`` 转写一段音频。"""

        response = self._client.audio.transcriptions.create(
            model=self._stt_model,
            file=(filename, audio),
        )
        # SDK 返回对象带 .text；兼容直接返回字符串的实现。
        return getattr(response, "text", None) or str(response)

    def synthesize(self, *, text: str, voice: str | None = None) -> bytes:
        """调 ``audio.speech.create`` 合成一段语音，返回 mp3 字节。"""

        response = self._client.audio.speech.create(
            model=self._tts_model,
            voice=voice or self._tts_voice,
            input=text,
        )
        # 新版 SDK 返回带 .content（bytes）的响应对象；兼容直接返回 bytes。
        content = getattr(response, "content", None)
        if content is not None:
            return content
        read = getattr(response, "read", None)
        if callable(read):
            return read()
        return bytes(response)


class FakeVoiceClient(VoiceClient):
    """测试用：返回预设转写 / 音频，并记录调用参数。"""

    def __init__(
        self,
        *,
        transcript: str = "测试转写文本",
        audio: bytes = b"FAKE_AUDIO",
    ) -> None:
        self._transcript = transcript
        self._audio = audio
        self.transcribe_calls: list[dict] = []
        self.synthesize_calls: list[dict] = []

    def transcribe(self, *, audio: bytes, filename: str) -> str:
        self.transcribe_calls.append({"audio": audio, "filename": filename})
        return self._transcript

    def synthesize(self, *, text: str, voice: str | None = None) -> bytes:
        self.synthesize_calls.append({"text": text, "voice": voice})
        return self._audio


@dataclass
class RunResult:
    """子进程执行结果（便于注入 fake runner 做单测）。"""

    returncode: int
    stdout: bytes
    stderr: bytes = b""


# runner(cmd, stdin=None) -> RunResult
Runner = Callable[..., RunResult]


def _default_runner(cmd: list[str], stdin: bytes | None = None) -> RunResult:
    """默认子进程执行器：包一层 subprocess.run。"""

    proc = subprocess.run(  # noqa: S603 — 命令由可信配置拼装，非用户输入
        cmd,
        input=stdin,
        capture_output=True,
    )
    return RunResult(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


class LocalVoiceClient(VoiceClient):
    """真离线本地语音：whisper.cpp 转写（子进程二进制）+ piper 合成（Python 绑定）。

    - 转写：先用 ffmpeg 把上传音频转成 16kHz 单声道 WAV，再交给 whisper.cpp 二进制
      （``-nt`` 关时间戳，转写文本打到 stdout）。
    - 合成：用 ``piper-tts`` Python 包（``PiperVoice``）加载 onnx 语音模型直接产 WAV。
      不走预编译 piper 二进制——它的 onnxruntime.dll 在部分环境会崩，且各平台二进制
      不同；Python 包跨 Windows/Linux 一致，便于部署。

    whisper 二进制 / 模型路径、piper 模型路径全部注入。``runner`` 替换子进程便于单测；
    ``piper_synth`` 注入一个 ``(text) -> wav_bytes`` 可绕过真实模型加载做单测。
    """

    def __init__(
        self,
        *,
        whisper_bin: str,
        whisper_model: str,
        language: str,
        piper_model: str,
        ffmpeg_bin: str = "ffmpeg",
        runner: Runner | None = None,
        piper_synth: Callable[[str], bytes] | None = None,
    ) -> None:
        self._whisper_bin = whisper_bin
        self._whisper_model = whisper_model
        self._language = language
        self._piper_model = piper_model
        self._ffmpeg_bin = ffmpeg_bin
        self._runner = runner or _default_runner
        self._piper_synth = piper_synth
        self._piper_voice = None  # lazy 加载并缓存的 PiperVoice

    def transcribe(self, *, audio: bytes, filename: str) -> str:
        with tempfile.TemporaryDirectory(prefix="knowcarp-stt-") as tmp:
            src = Path(tmp) / (filename or "audio.webm")
            src.write_bytes(audio)
            wav = Path(tmp) / "converted.wav"

            convert = self._runner(
                [
                    self._ffmpeg_bin,
                    "-y",
                    "-i",
                    str(src),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    "-f",
                    "wav",
                    str(wav),
                ]
            )
            if convert.returncode != 0:
                raise RuntimeError(
                    f"ffmpeg 音频转码失败：{convert.stderr.decode('utf-8', 'ignore')[:200]}"
                )

            result = self._runner(
                [
                    self._whisper_bin,
                    "-m",
                    self._whisper_model,
                    "-l",
                    self._language,
                    "-nt",
                    "-f",
                    str(wav),
                ]
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"whisper.cpp 转写失败：{result.stderr.decode('utf-8', 'ignore')[:200]}"
                )
            return result.stdout.decode("utf-8", "ignore").strip()

    def synthesize(self, *, text: str, voice: str | None = None) -> bytes:
        if self._piper_synth is not None:
            return self._piper_synth(text)
        return self._default_piper_synth(text)

    def _default_piper_synth(self, text: str) -> bytes:
        """用 piper-tts Python 包把文本合成为 WAV 字节（lazy 加载并缓存模型）。

        自己用 ``voice.synthesize()`` 产出的 AudioChunk 拼 WAV，而不用便利方法
        ``synthesize_wav()``——后者在 uvicorn worker 线程里不会写出 WAV 头
        （# channels not specified）。自拼方式跨线程 / 跨平台都稳。
        """

        voice = self._load_piper_voice()
        return _chunks_to_wav(list(voice.synthesize(text)))

    def _load_piper_voice(self):
        if self._piper_voice is None:
            try:
                from piper import PiperVoice
            except ImportError as exc:  # pragma: no cover - 环境缺包
                raise RuntimeError(
                    "未安装 piper-tts。请运行：pip install piper-tts"
                    "（或 pip install -e \".[voice]\"）。"
                ) from exc
            # config 自动找同名 <model>.json
            self._piper_voice = PiperVoice.load(self._piper_model)
        return self._piper_voice


def _chunks_to_wav(chunks: list) -> bytes:
    """把 piper AudioChunk 列表拼成标准 WAV 字节。

    采样率 / 声道 / 位宽取首个 chunk 自带的元数据；无 chunk 时给一段合法空 WAV
    （22050Hz / 单声道 / 16bit），避免 wave「# channels not specified」错误。
    """

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        if chunks:
            first = chunks[0]
            wav.setnchannels(first.sample_channels)
            wav.setsampwidth(first.sample_width)
            wav.setframerate(first.sample_rate)
        else:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
        for chunk in chunks:
            wav.writeframes(chunk.audio_int16_bytes)
    return buffer.getvalue()


def build_local_voice_client(
    settings,
    *,
    runner: Runner | None = None,
    piper_synth: Callable[[str], bytes] | None = None,
) -> VoiceClient:
    """根据配置构造 :class:`LocalVoiceClient`。

    whisper.cpp 二进制 / 模型、piper 模型任一缺失都抛 :class:`VoiceConfigError`，
    端点据此返回 503，提示用户先跑安装脚本下载模型 / 配置路径。
    （piper 走 Python 包，只需模型路径，不需要二进制。）
    """

    missing = [
        name
        for name, value in (
            ("WHISPER_CPP_BIN", settings.whisper_cpp_bin),
            ("WHISPER_CPP_MODEL", settings.whisper_cpp_model),
            ("PIPER_MODEL", settings.piper_model),
        )
        if not value
    ]
    if missing:
        raise VoiceConfigError(
            "离线语音引擎未就绪，缺少配置："
            + "、".join(missing)
            + "。请运行 scripts/setup_voice.py 下载模型并在 .env 配置路径。"
        )

    return LocalVoiceClient(
        whisper_bin=settings.whisper_cpp_bin,
        whisper_model=settings.whisper_cpp_model,
        language=settings.whisper_cpp_language,
        piper_model=settings.piper_model,
        ffmpeg_bin=settings.ffmpeg_bin or "ffmpeg",
        runner=runner,
        piper_synth=piper_synth,
    )


def build_voice_client(settings, *, client_factory=None) -> VoiceClient:
    """根据配置构造 :class:`OpenAIVoiceClient`。

    凭据优先用 ``VOICE_*``，缺失时回退到 ``LLM_*``；两者皆无则抛
    :class:`VoiceConfigError`。

    Args:
        settings: 应用 ``Settings`` 实例。
        client_factory: 测试可注入 ``(api_key, base_url, timeout) -> client``。
    """

    api_key = settings.voice_effective_api_key
    if not api_key:
        raise VoiceConfigError(
            "语音 API 未配置：请在后端 .env 设置 VOICE_API_KEY"
            "（或复用 LLM_API_KEY，但注意 DeepSeek 无 audio 接口）。"
        )

    return OpenAIVoiceClient(
        api_key=api_key,
        base_url=settings.voice_effective_base_url,
        stt_model=settings.voice_stt_model,
        tts_model=settings.voice_tts_model,
        tts_voice=settings.voice_tts_voice,
        client_factory=client_factory,
    )
