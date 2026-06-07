"""用真实 LLM 验证 grounding evaluator 的过滤+判定效果。

运行方式：
    cd Knowcarp/backend && python ../tests/verify_grounding_live.py

需要 .env 中配置好 LLM_API_KEY。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv

load_dotenv(ROOT / "backend" / ".env")

from langchain_core.documents import Document

from app.config import Settings
from app.rag.grounding import GroundingEvaluator

settings = Settings(_env_file=str(ROOT / "backend" / ".env"))
evaluator = GroundingEvaluator(config=settings)


def fake_docs(score: float = 0.5) -> list[Document]:
    return [
        Document(
            page_content="华南理工大学五山校区图书馆开放时间为周一至周日 8:00-22:00。",
            metadata={"file_name": "campus_faq.json", "score": score},
        )
    ]


TEST_CASES = [
    # (输入, 期望 answer_found, 说明)
    # --- 应被规则过滤拦截（不调 LLM） ---
    ("你好", True, "纯问候"),
    ("谢谢", True, "感谢回复"),
    ("测试", True, "测试输入"),
    ("哈哈哈哈哈", True, "纯情绪"),
    ("你是谁", True, "问系统身份"),
    ("sb", True, "辱骂"),
    ("asdfasdf", True, "键盘乱按"),
    # --- 应走 LLM 判定 ---
    ("图书馆几点关门", True, "知识库有答案"),
    ("今年体测什么时候开始", False, "知识库无答案的校园问题"),
    ("教务处电话是多少", False, "知识库无答案的校园问题"),
]


def main():
    print(f"{'输入':<20} {'期望':^6} {'实际':^6} {'结果':^6} {'说明'}")
    print("-" * 70)

    passed = 0
    failed = 0
    for question, expected_found, desc in TEST_CASES:
        docs = fake_docs(0.5)
        result = evaluator.evaluate(question, docs)
        actual = result.answer_found
        ok = actual == expected_found
        status = "OK" if ok else "FAIL"
        if ok:
            passed += 1
        else:
            failed += 1
        found_str = "found" if actual else "miss"
        expect_str = "found" if expected_found else "miss"
        print(f"{question:<20} {expect_str:^6} {found_str:^6} {status:^6} {desc}")
        if not ok:
            if result.contribution_suggestion:
                print(f"    -> draft: {result.contribution_suggestion.title}")

    print("-" * 70)
    print(f"PASSED: {passed}, FAILED: {failed}, TOTAL: {passed + failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
