import json
from pathlib import Path
from src.collector.loaders import DirectoryLoader, JsonFaqLoader
from src.collector.schema import RawItem


def collect_all(data_dir: str = "data/raw", output_path: str = "data/knowledge_base.json") -> list[RawItem]:
    """
    Entry point: collect all data sources and dump to a unified JSON file.
    Returns the list of collected RawItems.
    """
    # Collect from all raw data files
    loader = DirectoryLoader(data_dir, "综合")
    items = loader.collect()

    # Validate
    errors: list[str] = []
    for item in items:
        if not item.title.strip():
            errors.append(f"EMPTY_TITLE: {item.source}")
        if not item.content.strip():
            errors.append(f"EMPTY_CONTENT: {item.source} title={item.title}")

    if errors:
        print(f"[WARN] {len(errors)} validation issue(s):")
        for e in errors:
            print(f"  - {e}")
    else:
        print(f"[OK] All {len(items)} items validated.")

    # Write output
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump([item.to_dict() for item in items], f, ensure_ascii=False, indent=2)

    print(f"[DONE] {len(items)} items written to {output_path}")
    return items


if __name__ == "__main__":
    collect_all()
