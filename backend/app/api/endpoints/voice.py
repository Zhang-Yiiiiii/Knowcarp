"""语音转写 / 合成端点：对话语音能力的「API 方案」后端代理。

- ``POST /voice/transcribe``：上传音频片段（multipart），返回转写文本。
- ``POST /voice/speech``：提交文本，返回 audio/mpeg 二进制供前端播放。

凭据缺失（未配 VOICE_*/LLM_*）时依赖层返回 503。底层走 OpenAI 兼容 audio
接口，详见 ``app/llm/voice_client.py``。
"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app.api.dependencies import get_local_voice_client, get_voice_client
from app.llm.voice_client import VoiceClient

router = APIRouter()


class TranscribeResponse(BaseModel):
    """转写结果。"""

    text: str


class SpeechRequest(BaseModel):
    """文本转语音请求。"""

    text: str = Field(min_length=1, max_length=4000)
    voice: str | None = None

    @field_validator("text")
    @classmethod
    def _strip_and_require(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("待朗读文本不能为空。")
        return stripped


@router.post("/voice/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    client: VoiceClient = Depends(get_voice_client),
) -> TranscribeResponse:
    """把上传的音频片段转写为文本。"""

    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=422, detail="上传的音频为空。")

    text = client.transcribe(audio=audio, filename=file.filename or "audio.webm")
    return TranscribeResponse(text=text)


@router.post("/voice/speech")
def synthesize_speech(
    request: SpeechRequest,
    client: VoiceClient = Depends(get_voice_client),
) -> Response:
    """把文本合成为语音，返回 audio/mpeg 二进制。"""

    audio = client.synthesize(text=request.text, voice=request.voice)
    return Response(content=audio, media_type="audio/mpeg")


# ---------- 离线本地链路：whisper.cpp + piper ----------


@router.post("/voice/local/transcribe", response_model=TranscribeResponse)
async def transcribe_audio_local(
    file: UploadFile = File(...),
    client: VoiceClient = Depends(get_local_voice_client),
) -> TranscribeResponse:
    """离线 whisper.cpp 把上传音频转写为文本。"""

    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=422, detail="上传的音频为空。")

    text = client.transcribe(audio=audio, filename=file.filename or "audio.webm")
    return TranscribeResponse(text=text)


@router.post("/voice/local/speech")
def synthesize_speech_local(
    request: SpeechRequest,
    client: VoiceClient = Depends(get_local_voice_client),
) -> Response:
    """离线 piper 把文本合成为语音，返回 audio/wav 二进制。"""

    audio = client.synthesize(text=request.text, voice=request.voice)
    return Response(content=audio, media_type="audio/wav")
