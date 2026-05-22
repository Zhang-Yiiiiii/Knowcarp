"""演示 driver：用合成数据 + 真实 bge 让 /reco/recommendations 返回真实推荐。

设置 RECO_BGE_MODEL_PATH 开启后端「演示模式」，用 TestClient 调真实端点
（产出**等同 HTTP API 返回**），打印几个用户的推荐 JSON，体现「不同用户得到
不同的定向推荐、匿名走热度兜底」。结果基于合成数据，非真实推荐。

用法（仓库根 软件实训/ 下）：
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \\
      Knowcarp-backend/.venv/Scripts/python.exe \\
      Knowcarp-reco/eval/reco/demo_recommendations.py \\
      --bge-path "C:/Users/<you>/.cache/modelscope/hub/models/BAAI/bge-small-zh-v1___5"
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description="推荐 API 演示")
    parser.add_argument("--bge-path", default=os.environ.get("RECO_BGE_MODEL_PATH"))
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if not args.bge_path:
        print("需要 --bge-path 或环境变量 RECO_BGE_MODEL_PATH")
        return 1

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # 防 Windows 控制台中文乱码
    except Exception:
        pass

    os.environ["RECO_BGE_MODEL_PATH"] = args.bge_path

    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    print("开启演示模式（合成数据 + 真实 bge）；首次请求会加载 bge，请稍候…\n")

    for user_id in ["user-001", "user-007", None]:
        query = f"/reco/recommendations?limit={args.limit}"
        if user_id:
            query += f"&user_id={user_id}"
        response = client.get(query)
        label = user_id or "(匿名 → 冷启动 / 热度兜底)"
        print(f"===== user_id={label} | HTTP {response.status_code} =====")
        print(json.dumps(response.json(), ensure_ascii=False, indent=2))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
