"""Relevancy filter — three-layer check to keep only SCUT-related articles."""

from __future__ import annotations

import re
import logging

from crawler.pipeline.validator import ValidatedItem

logger = logging.getLogger(__name__)

# Layer 1: Trusted sources — known SCUT accounts and official sites
TRUSTED_SOURCES = {
    "华南理工大学", "鲤工包打听", "今日华园", "华工后勤",
    "华南理工大学图书馆", "华南理工大学招生办", "华南理工大学研究生",
    "华南理工大学学生会", "华工社联", "华南理工大学学生就业指导中心",
    "华南理工大学研招办", "华南理工大学自动化学院",
}

# Layer 2: Strong signal — these identifiers almost NEVER appear in non-SCUT articles
STRONG_MARKERS = re.compile(
    r"华工|华南理工|华园(?!网|区|路)|鲤工|本科生院|研究生院|笃行楼|百步梯|"
    r"SCUT|scut\.edu|大学城校区|广州国际校区|五山校区",
)

# Layer 3: Campus topic + SCUT location
CAMPUS_TOPICS = re.compile(
    r"食堂|饭堂|校车|校巴|宿舍|报修|选课|教务|学分|绩点|通选|辅修|"
    r"校园卡|一卡通|借书|图书馆|社团|招新|奖学金|助学|军训|报到|入学|"
    r"毕业典礼|答辩|学位|辅修|转专业|考试安排|补考|重修|"
    r"寒暑假|校历|作息|军训"
)
SCUT_PLACES = re.compile(
    r"五山|大学城|国际校区|番禺|天河|C\d{1,2}\s*[栋号楼]|"
    r"东区|西区|南区|北区|一饭|二饭|三饭|北一|北二|西区饭堂|"
    r"华工|包打听|笃行|百步梯"
)


class Relevancy:
    """Filter articles to keep only SCUT-relevant content."""

    def filter(self, items: list[ValidatedItem]) -> list[ValidatedItem]:
        kept: list[ValidatedItem] = []
        rejected = 0

        for item in items:
            if self._is_relevant(item):
                kept.append(item)
            else:
                rejected += 1

        logger.info("Relevancy: %d → %d (%d irrelevant removed)",
                    len(items), len(kept), rejected)
        return kept

    def _is_relevant(self, item: ValidatedItem) -> bool:
        # Official website sources are always relevant
        if item.source_type == "official_website":
            return True

        # Layer 1: Trusted WeChat accounts
        for trusted in TRUSTED_SOURCES:
            if trusted in item.source:
                return True

        # Scope: check title + first 800 chars of content
        scope = f"{item.title}\n{item.content[:800]}"

        # Layer 2: Strong identifier markers
        if STRONG_MARKERS.search(scope):
            return True

        # Layer 3: Campus topic + SCUT-specific place
        has_topic = CAMPUS_TOPICS.search(scope)
        has_place = SCUT_PLACES.search(scope)
        if has_topic and has_place:
            return True

        return False
