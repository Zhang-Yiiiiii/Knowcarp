import json
import re
from pathlib import Path
from src.collector.base import BaseCollector
from src.collector.schema import RawItem, SourceType


class JsonFaqLoader(BaseCollector):
    """Load FAQ data from a JSON file with [{question, answer, keywords}] format."""

    def collect(self) -> list[RawItem]:
        filepath = self.source
        with open(filepath, "r", encoding="utf-8") as f:
            entries = json.load(f)

        items: list[RawItem] = []
        for entry in entries:
            items.append(RawItem(
                source=filepath,
                source_type=SourceType.FAQ,
                category=self.category,
                title=entry.get("question", entry.get("title", "")),
                content=entry.get("answer", entry.get("content", "")),
                keywords=entry.get("keywords", []),
            ))
        return items


class MarkdownGuideLoader(BaseCollector):
    """
    Parse a structured Markdown guide file into RawItems.
    Splits on ## headings: each section becomes one item with heading as title
    and body as content. The H1 at the top is used as the fallback category.
    """

    def __init__(self, source: str, category: str, split_heading_level: int = 2, **kwargs):
        super().__init__(source, category, **kwargs)
        self.split_heading_level = split_heading_level

    def collect(self) -> list[RawItem]:
        filepath = Path(self.source)
        text = filepath.read_text(encoding="utf-8")

        # Split on ## (or specified level) headings
        heading_pattern = rf"^{'#' * self.split_heading_level}\s+(.+)$"
        sections = re.split(heading_pattern, text, flags=re.MULTILINE)

        # sections[0] = text before first ## (e.g., the H1 title line)
        # sections[1] = first ## heading text
        # sections[2] = body after first ## heading
        # sections[3] = second ## heading text
        # sections[4] = body after second ## heading
        # ...
        items: list[RawItem] = []
        # Skip index 0 (preamble before any ##)
        for i in range(1, len(sections), 2):
            heading = sections[i].strip()
            body = sections[i + 1].strip() if i + 1 < len(sections) else ""

            if not body:
                continue

            # Derive a short title; the heading is the natural title
            items.append(RawItem(
                source=str(filepath),
                source_type=SourceType.GUIDE,
                category=self.category,
                title=heading,
                content=body,
                keywords=self._extract_keywords(heading, body),
            ))
        return items

    @staticmethod
    def _extract_keywords(title: str, body: str) -> list[str]:
        """Derive simple keywords from the title."""
        keywords = [title.strip()]
        # Pull out any 【...】 or [...] tagged terms
        tagged = re.findall(r"【(.+?)】", body)
        keywords.extend(tagged)
        return keywords[:5]


class DirectoryLoader(BaseCollector):
    """Load all known-format files in a directory using the appropriate sub-loader."""

    def collect(self) -> list[RawItem]:
        dir_path = Path(self.source)
        if not dir_path.is_dir():
            raise ValueError(f"Not a directory: {self.source}")

        all_items: list[RawItem] = []
        for filepath in sorted(dir_path.iterdir()):
            if filepath.suffix == ".json":
                loader = JsonFaqLoader(str(filepath), self._category_for(filepath))
                all_items.extend(loader.collect())
            elif filepath.suffix == ".md":
                loader = MarkdownGuideLoader(str(filepath), self._category_for(filepath))
                all_items.extend(loader.collect())
            else:
                continue
        return all_items

    @staticmethod
    def _category_for(filepath: Path) -> str:
        name = filepath.stem
        mapping = {
            "campus_faq": "校园FAQ",
            "campus_guide": "校园指南",
            "private_verification_faq": "私有验证",
        }
        return mapping.get(name, "未分类")
