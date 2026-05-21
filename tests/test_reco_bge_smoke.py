"""真实 bge 模型的冒烟测试（慢测，默认跳过）。

默认不运行——它会真正加载本地 bge-small-zh 模型，慢且依赖本机模型缓存。
**开启方式**：设置环境变量 RECO_BGE_MODEL_PATH 指向本地 bge 模型目录，例如
    RECO_BGE_MODEL_PATH=C:\\Users\\<you>\\.cache\\modelscope\\hub\\models\\BAAI\\bge-small-zh-v1___5
再运行：pytest tests/test_reco_bge_smoke.py

它验证 P1 的核心前提：bge 真的在做中文语义编码、维度为 512、且同主题文本
的相似度高于异主题文本（VectorRecall 据此才有意义）。这一前提的正式量化
评估放在 P1.5（真实/外部数据基线）。
"""

import os
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.encoder import BgeTextEncoder

_BGE_PATH = os.environ.get("RECO_BGE_MODEL_PATH", "")

pytestmark = pytest.mark.skipif(
    not _BGE_PATH or not Path(_BGE_PATH).is_dir(),
    reason=(
        "未设置 RECO_BGE_MODEL_PATH 或路径不存在；"
        "设置为本地 bge 模型目录后方运行此真实模型冒烟测试。"
    ),
)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """两个向量的余弦相似度。"""

    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def test_real_bge_encodes_512_dim_vectors() -> None:
    """真实 bge 输出 512 维向量，批量编码形状与 dtype 正确。"""

    encoder = BgeTextEncoder(model_path=_BGE_PATH)
    vectors = encoder.encode(["图书馆几点开门", "食堂在哪里"])

    assert encoder.dimension == 512
    assert vectors.shape == (2, 512)
    assert vectors.dtype == np.float32


def test_real_bge_same_topic_more_similar_than_cross_topic() -> None:
    """同主题文本的相似度高于跨主题文本（VectorRecall 的语义前提）。"""

    encoder = BgeTextEncoder(model_path=_BGE_PATH)
    library_a, library_b, dining = encoder.encode(
        [
            "图书馆借阅区几点关门",
            "图书馆的开放时间是什么时候",
            "食堂的菜价贵不贵",
        ]
    )

    same_topic = _cosine(library_a, library_b)
    cross_topic = _cosine(library_a, dining)
    assert same_topic > cross_topic
