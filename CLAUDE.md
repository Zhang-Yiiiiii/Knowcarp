# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

KnowCarp（校园生活百事通）is a campus life Q&A service that ingests campus FAQs and documents into a local knowledge base, then provides natural language answers via RAG (Retrieval-Augmented Generation) with a lightweight Agent layer.

## Tech Stack

- Python (Google Python style guide — see `docs/Google开发规范.md`)
- RAG pipeline (knowledge base ingestion + retrieval)
- Lightweight Agent for natural language Q&A

## Project Structure

```
src/collector/           # Data collection module
  schema.py              # RawItem dataclass, SourceType enum
  base.py                # Abstract BaseCollector
  loaders.py             # JsonFaqLoader, MarkdownGuideLoader, DirectoryLoader
  runner.py              # collect_all() entry point
data/
  raw/                   # Raw source data
    campus_faq.json
    private_verification_faq.json
    campus_guide.md
  knowledge_base.json    # Unified output from collector (gitignored)
  sources.md             # Data source inventory and collection plan
docs/                    # Specifications and style guides
```

## Data

All data is in Chinese (Simplified). Raw data lives in `data/raw/`. The collector module (`src/collector/`) normalizes heterogeneous sources into a unified `RawItem` schema with fields: `source`, `source_type` (faq/guide/official_website/wechat/pdf/manual), `category`, `title`, `content`, `keywords`, `collected_at`.

Run the collector:
```bash
python -m src.collector.runner
```

Output goes to `data/knowledge_base.json` (gitignored).

## Coding Standards

Follow the Google Python Style Guide documented in `docs/Google开发规范.md`. Key points:
- Use `pylint` with Google's pylintrc
- 4-space indentation, 80-char line limit
- Module-level imports only (import modules, not individual functions)
- Descriptive names: `lower_with_under` for functions/variables, `CapWords` for classes
- Type annotations required on all public APIs
- Docstrings follow Google style (Args/Returns/Raises sections)

## Commands

No build/lint/test tooling is configured yet. As the project takes shape, a typical Python project setup would be expected:
- `pylint` for linting per the style guide
- `pytest` for tests
- Virtual environment (venv/conda) for dependency management
