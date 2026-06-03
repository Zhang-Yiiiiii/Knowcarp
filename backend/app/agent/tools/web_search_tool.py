"""Tavily web search tool adapter for LangChain agents."""

from __future__ import annotations

from typing import Any

from langchain.tools import tool
from langchain_core.documents import Document
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field
from tavily import TavilyClient

from app.config import Settings, settings
from app.utils.text_utils import truncate_text

_PER_RESULT_LIMIT = 800

_SEARCH_DESCRIPTION = (
    "Search the web for information not available in the campus knowledge "
    "base, such as real-time news, external policies, or public events. "
    "Use this only when the campus knowledge base does not contain the "
    "answer."
)


class WebSearchToolInput(BaseModel):
    """Input schema for the web search tool."""

    query: str = Field(min_length=2, max_length=500)


class WebSearchTool:
    """Adapt Tavily search into a LangChain-compatible tool."""

    def __init__(
        self,
        config: Settings = settings,
    ) -> None:
        """Store the runtime config used by the tool.

        Args:
            config: Runtime settings loaded from environment variables.
        """

        self._config = config

    def _is_available(self) -> bool:
        """Whether the web search tool is properly configured."""

        return (
            self._config.web_search_enabled
            and bool(self._config.tavily_api_key)
        )

    def as_tool(self) -> BaseTool | None:
        """Expose the web search adapter as a LangChain structured tool.

        Returns:
            A LangChain tool, or ``None`` when not configured.
        """

        if not self._is_available():
            return None

        client = TavilyClient(api_key=self._config.tavily_api_key)
        max_results = self._config.web_search_max_results
        timeout = self._config.web_search_timeout_seconds

        @tool(
            "web_search",
            description=_SEARCH_DESCRIPTION,
            args_schema=WebSearchToolInput,
            response_format="content",
        )
        def web_search(query: str) -> str:
            """Search the web for information outside the campus knowledge base."""

            try:
                response = client.search(
                    query=query,
                    search_depth="basic",
                    max_results=max_results,
                    include_answer=False,
                    include_raw_content=False,
                    timeout=timeout,
                )
            except Exception:
                return (
                    "Web search is temporarily unavailable. "
                    "Please try again later."
                )

            results = response.get("results", [])
            if not results:
                return "No relevant web results found."

            lines: list[str] = []
            for index, result in enumerate(results, start=1):
                title = result.get("title") or "Untitled"
                url = result.get("url") or ""
                content = truncate_text(
                    result.get("content") or "", limit=_PER_RESULT_LIMIT
                )
                lines.append(f"[{index}] {title}\n{content}\n{url}")

            return "\n\n".join(lines)

        return web_search

    def search(self, query: str) -> list[Document]:
        """Run a web search and return LangChain documents for sources.

        Args:
            query: The search query string.

        Returns:
            A list of documents with ``source_type="web"`` metadata.
        """

        if not self._is_available():
            return []

        try:
            client = TavilyClient(api_key=self._config.tavily_api_key)
            response = client.search(
                query=query,
                search_depth="basic",
                max_results=self._config.web_search_max_results,
                include_answer=False,
                include_raw_content=False,
                timeout=self._config.web_search_timeout_seconds,
            )
        except Exception:
            return []

        documents: list[Document] = []
        for result in response.get("results", []):
            documents.append(
                Document(
                    page_content=str(result.get("content") or ""),
                    metadata={
                        "source_path": str(result.get("url") or ""),
                        "file_name": str(result.get("title") or "Web Search"),
                        "score": float(result.get("score") or 0),
                        "source_type": "web",
                    },
                )
            )
        return documents
