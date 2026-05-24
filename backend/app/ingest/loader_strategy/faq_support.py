"""FAQ helpers shared by FAQ-related loader strategies."""

from pathlib import Path

from llama_index.core import Document

from app.ingest.loader_strategy.helpers import with_default_file_metadata


def is_faq_payload(payload: object) -> bool:
    """Return whether the JSON payload matches the FAQ schema."""

    if isinstance(payload, dict):
        return isinstance(payload.get("faqs"), list)

    if not isinstance(payload, list):
        return False
    if not payload:
        return True
    return all(is_faq_record(record) for record in payload)


def is_faq_record(record: object) -> bool:
    """Return whether a record looks like an FAQ row."""

    return isinstance(record, dict) and (
        "question" in record or "answer" in record
    )


def faq_documents_from_payload(path: Path, payload: object) -> list[Document]:
    """Convert an FAQ JSON payload into documents."""

    if isinstance(payload, dict):
        records = payload.get("faqs", [])
    else:
        records = payload

    return [
        faq_record_to_document(record, path, index)
        for index, record in enumerate(records, start=1)
    ]


def faq_record_to_document(record: dict, path: Path, index: int) -> Document:
    """Convert one FAQ record into a LlamaIndex document."""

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

    metadata = with_default_file_metadata(
        {
            "question": question,
            "faq_index": index,
        },
        path,
    )
    return Document(text=text, metadata=metadata)