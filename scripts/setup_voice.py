#!/usr/bin/env python3
"""准备「离线本地语音」链路所需的二进制与模型（whisper.cpp 转写 + piper 合成）。

跨平台（Windows / Linux）一键环境准备，是离线语音方案的**单一安装入口**——
``setup_voice.ps1`` 与 ``setup_voice.sh`` 都只是调用本脚本的薄包装。

做的事：
  1. 下载 whisper.cpp 二进制（Windows 取预编译；Linux 源码 cmake 编译）+ ggml 中文模型；
  2. 下载 piper 二进制（Windows/Linux 各自预编译）+ 中文语音模型（onnx + json）；
  3. 准备 ffmpeg（whisper.cpp 需要它把音频转 16k 单声道 WAV）：优先用系统 PATH 上的，
     否则下载静态构建；
  4. 把解析到的路径写入仓库根 .env（WHISPER_CPP_* / PIPER_* / FFMPEG_BIN）；
  5. 跑一次自检并汇总。

所有下载物落在仓库根 ``models/voice/``（已被 .gitignore 忽略，不进版本库）。
可重复运行：已存在的文件默认跳过，``--force`` 重新下载。
某项失败时打印手动指引而非中断整个流程。

用法::

    python scripts/setup_voice.py
    python scripts/setup_voice.py --whisper-model small --force
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VOICE_DIR = REPO_ROOT / "models" / "voice"
BIN_DIR = VOICE_DIR / "bin"
MODEL_DIR = VOICE_DIR / "models"
ENV_FILE = REPO_ROOT / ".env"

WHISPER_REPO = "ggml-org/whisper.cpp"
WHISPER_PINNED_TAG = "v1.8.5"  # 解析最新 tag 失败时的回退版本
HF_WHISPER_MODEL_BASE = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main"

PIPER_VOICE_NAME = "zh_CN-huayan-medium"
PIPER_VOICE_BASE = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/zh/zh_CN/huayan/medium"
)

FFMPEG_WIN_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_LINUX_URL = (
    "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
)

IS_WINDOWS = platform.system() == "Windows"


# ---------------- 输出小工具 ----------------
def step(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def ok(msg: str) -> None:
    print(f"    [OK] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"    [!]  {msg}", flush=True)


# ---------------- 下载 / 解压 ----------------
def download(url: str, dest: Path, force: bool) -> bool:
    """下载到 dest；已存在且非 force 跳过。失败返回 False（不抛）。"""

    if dest.exists() and not force:
        ok(f"已存在，跳过：{dest.name}")
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        print(f"    下载 {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "knowcarp-setup"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length", 0))
            read = 0
            next_mark = 20
            while True:
                chunk = resp.read(1 << 20)  # 1MB
                if not chunk:
                    break
                fh.write(chunk)
                read += len(chunk)
                if total:
                    pct = read * 100 // total
                    if pct >= next_mark:
                        print(f"      {pct}%  ({read // 1024 // 1024}MB)", flush=True)
                        next_mark += 20
        tmp.replace(dest)
        ok(f"已保存：{dest}")
        return True
    except Exception as exc:  # noqa: BLE001
        warn(f"下载失败：{url}\n         {type(exc).__name__}: {str(exc)[:160]}")
        tmp.unlink(missing_ok=True)
        return False


def extract(archive: Path, target: Path, force: bool) -> bool:
    if target.exists() and any(target.iterdir()) and not force:
        ok(f"已解压，跳过：{target.name}")
        return True
    if force and target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    try:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(target)
        else:  # .tar.* / .tgz / .tar.xz
            with tarfile.open(archive) as tf:
                tf.extractall(target)
        ok(f"已解压到：{target}")
        return True
    except Exception as exc:  # noqa: BLE001
        warn(f"解压失败：{archive} -> {exc}")
        return False


def find_file(root: Path, names: list[str]) -> Path | None:
    for name in names:
        for hit in root.rglob(name):
            if hit.is_file():
                return hit
    return None


# ---------------- 解析 whisper 最新 tag ----------------
def resolve_whisper_tag() -> str:
    """跟随 releases/latest 重定向拿最新 tag，失败回退 pinned。"""

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):  # noqa: ANN002, ANN003
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    try:
        opener.open(
            f"https://github.com/{WHISPER_REPO}/releases/latest", timeout=30
        )
    except urllib.error.HTTPError as exc:  # 302 走这里
        loc = exc.headers.get("Location", "")
        if "/tag/" in loc:
            return loc.rstrip("/").split("/tag/")[-1]
    except Exception:  # noqa: BLE001
        pass
    return WHISPER_PINNED_TAG


# ---------------- whisper.cpp ----------------
def setup_whisper(force: bool, model_size: str) -> tuple[str | None, str | None]:
    step("whisper.cpp 二进制")
    whisper_bin: str | None = None

    if IS_WINDOWS:
        tag = resolve_whisper_tag()
        url = (
            f"https://github.com/{WHISPER_REPO}/releases/download/{tag}/"
            "whisper-blas-bin-x64.zip"
        )
        zip_path = BIN_DIR / "whisper-blas-bin-x64.zip"
        extract_dir = BIN_DIR / "whisper"
        if download(url, zip_path, force) and extract(zip_path, extract_dir, force):
            hit = find_file(extract_dir, ["whisper-cli.exe", "main.exe"])
            if hit:
                whisper_bin = str(hit)
                ok(f"二进制：{whisper_bin}")
            else:
                warn("解压后未找到 whisper-cli.exe / main.exe。")
    else:
        whisper_bin = build_whisper_linux(force)

    step(f"whisper ggml 模型（{model_size}）")
    model_path = MODEL_DIR / f"ggml-{model_size}.bin"
    have_model = download(
        f"{HF_WHISPER_MODEL_BASE}/ggml-{model_size}.bin", model_path, force
    )
    return whisper_bin, (str(model_path) if have_model else None)


def build_whisper_linux(force: bool) -> str | None:
    """Linux 无官方预编译二进制——源码 cmake 编译。需要 git + cmake + 编译器。"""

    src = BIN_DIR / "whisper.cpp-src"
    built = src / "build" / "bin" / "whisper-cli"
    if built.exists() and not force:
        ok(f"已编译，跳过：{built}")
        return str(built)

    missing = [t for t in ("git", "cmake") if shutil.which(t) is None]
    if missing:
        warn(
            "Linux 下需源码编译 whisper.cpp，但缺少：" + ", ".join(missing) + "。\n"
            "         请先安装（Debian/Ubuntu）：sudo apt-get install -y git cmake build-essential\n"
            "         然后重跑本脚本。"
        )
        return None
    try:
        if force and src.exists():
            shutil.rmtree(src, ignore_errors=True)
        if not src.exists():
            print("    git clone whisper.cpp …")
            subprocess.run(
                ["git", "clone", "--depth", "1",
                 f"https://github.com/{WHISPER_REPO}.git", str(src)],
                check=True,
            )
        print("    cmake 编译（Release，可能几分钟）…")
        subprocess.run(["cmake", "-B", str(src / "build"), "-S", str(src),
                        "-DCMAKE_BUILD_TYPE=Release"], check=True)
        subprocess.run(["cmake", "--build", str(src / "build"),
                        "--config", "Release", "-j"], check=True)
        if built.exists():
            ok(f"二进制：{built}")
            return str(built)
        hit = find_file(src / "build", ["whisper-cli", "main"])
        if hit:
            ok(f"二进制：{hit}")
            return str(hit)
        warn("编译完成但未找到 whisper-cli，请手动检查 build 目录。")
    except subprocess.CalledProcessError as exc:
        warn(f"whisper.cpp 编译失败：{exc}")
    return None


# ---------------- piper（Python 包，跨平台一致） ----------------
def setup_piper(force: bool) -> tuple[bool, str | None]:
    """确保 piper-tts 已安装并下载中文语音模型。返回 (piper_ready, model_path)。

    合成走 piper-tts Python 包（onnxruntime），不再下载平台相关的预编译二进制——
    后者 onnxruntime.dll 在部分环境会崩，且 Windows/Linux 二进制不同。pip 包跨平台一致。
    """

    step("piper-tts Python 包")
    piper_ready = False
    try:
        import piper  # noqa: F401

        piper_ready = True
        ok("piper-tts 已安装")
    except ImportError:
        print("    安装 piper-tts …")
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "piper-tts"], check=True
            )
            import piper  # noqa: F401, F811

            piper_ready = True
            ok("piper-tts 安装完成")
        except Exception as exc:  # noqa: BLE001
            warn(f"piper-tts 安装失败：{exc}\n         请手动：pip install piper-tts")

    step(f"piper 中文语音模型（{PIPER_VOICE_NAME}）")
    onnx = MODEL_DIR / f"{PIPER_VOICE_NAME}.onnx"
    onnx_json = MODEL_DIR / f"{PIPER_VOICE_NAME}.onnx.json"
    have = download(f"{PIPER_VOICE_BASE}/{PIPER_VOICE_NAME}.onnx", onnx, force) and download(
        f"{PIPER_VOICE_BASE}/{PIPER_VOICE_NAME}.onnx.json", onnx_json, force
    )
    return piper_ready, (str(onnx) if have else None)


# ---------------- ffmpeg ----------------
def setup_ffmpeg(force: bool) -> str | None:
    step("ffmpeg（音频转码，whisper.cpp 需要）")
    found = shutil.which("ffmpeg")
    if found:
        ok(f"已在 PATH：{found}")
        return found

    if IS_WINDOWS:
        archive = BIN_DIR / "ffmpeg-release-essentials.zip"
        extract_dir = BIN_DIR / "ffmpeg"
        if download(FFMPEG_WIN_URL, archive, force) and extract(archive, extract_dir, force):
            hit = find_file(extract_dir, ["ffmpeg.exe"])
            if hit:
                ok(f"二进制：{hit}")
                return str(hit)
    else:
        archive = BIN_DIR / "ffmpeg-static.tar.xz"
        extract_dir = BIN_DIR / "ffmpeg"
        if download(FFMPEG_LINUX_URL, archive, force) and extract(archive, extract_dir, force):
            hit = find_file(extract_dir, ["ffmpeg"])
            if hit:
                try:
                    os.chmod(hit, 0o755)
                except OSError:
                    pass
                ok(f"二进制：{hit}")
                return str(hit)
    warn("ffmpeg 未就绪。Windows 可 `winget install Gyan.FFmpeg`；Linux 可 `sudo apt-get install -y ffmpeg`。")
    return None


# ---------------- 写 .env ----------------
def set_env_key(key: str, value: str | None) -> None:
    if not value:
        return
    lines: list[str] = []
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    line = f"{key}={value}"
    for i, existing in enumerate(lines):
        stripped = existing.lstrip()
        if stripped.startswith(f"{key}=") or stripped.startswith(f"{key} ="):
            lines[i] = line
            break
    else:
        lines.append(line)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok(line)


def main() -> int:
    parser = argparse.ArgumentParser(description="准备离线语音引擎（whisper.cpp + piper）")
    parser.add_argument(
        "--whisper-model", choices=["tiny", "base", "small"], default="base",
        help="whisper ggml 模型规格（越大越准越慢，默认 base）",
    )
    parser.add_argument("--force", action="store_true", help="重新下载/编译已存在的文件")
    args = parser.parse_args()

    print(f"平台：{platform.system()} {platform.machine()}；下载物目录：{VOICE_DIR}")
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    whisper_bin, whisper_model = setup_whisper(args.force, args.whisper_model)
    piper_ready, piper_model = setup_piper(args.force)
    ffmpeg_bin = setup_ffmpeg(args.force)

    step("写入 .env")
    set_env_key("WHISPER_CPP_BIN", whisper_bin)
    set_env_key("WHISPER_CPP_MODEL", whisper_model)
    set_env_key("WHISPER_CPP_LANGUAGE", "zh")
    set_env_key("PIPER_MODEL", piper_model)
    set_env_key("FFMPEG_BIN", ffmpeg_bin or "ffmpeg")

    step("自检")
    checks = {
        "whisper.cpp 二进制": bool(whisper_bin and Path(whisper_bin).exists()),
        "whisper 模型": bool(whisper_model),
        "piper-tts 包": piper_ready,
        "piper 模型": bool(piper_model),
        "ffmpeg": bool(ffmpeg_bin),
    }
    for name, good in checks.items():
        (ok if good else warn)(name + ("：就绪" if good else "：缺失"))

    print("")
    if all(checks.values()):
        print("离线语音环境已就绪。重启后端后，前端「设置 > 语音 > 离线（本机模型）」即可使用。")
        return 0
    print("部分组件未就绪，请按上面的 [!] 提示补齐后重跑。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
