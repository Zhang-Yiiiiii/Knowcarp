"""Document loaders for FAQ files and campus knowledge documents."""

import csv
import json
from pathlib import Path

from llama_index.core import Document, SimpleDirectoryReader

FAQ_EXTENSIONS = {".json", ".csv"}
FILE_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


def load_documents(data_dir: Path) -> list[Document]:
    """Load supported FAQ and document files from a directory tree.

    Args:
        data_dir: Root directory that contains FAQ files and raw documents.

    Returns:
        A flat list of LlamaIndex documents built from supported files.

    Raises:
        FileNotFoundError: Raised when the input directory does not exist.
    """

    if not data_dir.exists():
        raise FileNotFoundError(f"数据目录不存在：{data_dir}")

    documents: list[Document] = []
    raw_files: list[Path] = []

    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue

        suffix = path.suffix.lower()
        if suffix in FAQ_EXTENSIONS:
            documents.extend(_load_faq_documents(path))
        elif suffix in FILE_EXTENSIONS:
            raw_files.append(path)

    if raw_files:
        reader = SimpleDirectoryReader(
            input_files=[str(path) for path in raw_files],
            filename_as_id=True,
            file_metadata=lambda filename: {
                "source_path": str(filename),
                "file_name": Path(filename).name,
                "source_type": Path(filename).suffix.lower().lstrip("."),
            },
        )
        documents.extend(reader.load_data())

    return documents


def _load_faq_documents(path: Path) -> list[Document]:
    """Dispatch FAQ loading by file extension."""

    if path.suffix.lower() == ".json":
        return _load_json_faq(path)
    return _load_csv_faq(path)


def _load_json_faq(path: Path) -> list[Document]:
    """Load FAQ documents from a JSON file.

    Args:
        path: JSON file path containing FAQ records.

    Returns:
        A list of documents converted from the JSON FAQ payload.
    """

    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        records = payload.get("faqs", [])
    else:
        records = payload

    return [
        _faq_record_to_document(record, path, index)
        for index, record in enumerate(records, start=1)
    ]


def _load_csv_faq(path: Path) -> list[Document]:
    """Load FAQ documents from a CSV file.

    Args:
        path: CSV file path containing FAQ rows.

    Returns:
        A list of documents converted from the CSV FAQ rows.
    """

    with path.open("r", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        return [
            _faq_record_to_document(record, path, index)
            for index, record in enumerate(reader, start=1)
        ]


def _faq_record_to_document(record: dict, path: Path, index: int) -> Document:
    """Convert a single FAQ record into a LlamaIndex document.

    Args:
        record: Raw FAQ mapping read from JSON or CSV.
        path: Source file path of the FAQ record.
        index: One-based record index inside the source file.

    Returns:
        A document with normalized text and source metadata.
    """

    question = str(record.get("question", "")).strip()
    answer = str(record.get("answer", "")).strip()
    keywords = record.get("keywords", [])

    if isinstance(keywords, str):
        keyword_list = [item.strip() for item in keywords.split(",") if item.strip()]
    else:
        keyword_list = [str(item).strip() for item in keywords if str(item).strip()]

    text = f"问题：{question}\n答案：{answer}"
    if keyword_list:
        text += f"\n关键词：{'、'.join(keyword_list)}"

    return Document(
        text=text,
        metadata={
            "source_path": str(path),
            "file_name": path.name,
            "source_type": path.suffix.lower().lstrip("."),
            "question": question,
            "faq_index": index,
        },
    )
