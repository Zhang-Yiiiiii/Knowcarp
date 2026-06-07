"""Tests for the web search tool adapter."""

from __future__ import annotations

from pathlib import Path
import sys
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))


def test_web_search_tool_unavailable_without_key() -> None:
    """Return None from as_tool when no API key is configured."""

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    config = Settings(
        _env_file=None,
        TAVILY_API_KEY=None,
        WEB_SEARCH_ENABLED=True,
    )
    tool_adapter = WebSearchTool(config=config)

    assert not tool_adapter._is_available()
    assert tool_adapter.as_tool() is None


def test_web_search_tool_available_with_key() -> None:
    """Return a tool when API key is configured."""

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    config = Settings(
        _env_file=None,
        TAVILY_API_KEY="tvly-test-key",
        WEB_SEARCH_ENABLED=True,
    )
    tool_adapter = WebSearchTool(config=config)

    assert tool_adapter._is_available()
    assert tool_adapter.as_tool() is not None


def test_web_search_tool_disabled_when_flag_off() -> None:
    """Return None when web_search_enabled is False."""

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    config = Settings(
        _env_file=None,
        TAVILY_API_KEY="tvly-test-key",
        WEB_SEARCH_ENABLED=False,
    )
    tool_adapter = WebSearchTool(config=config)

    assert not tool_adapter._is_available()
    assert tool_adapter.as_tool() is None


def test_web_search_tool_name_and_format(monkeypatch) -> None:
    """Expose the tool with the expected name and response_format."""

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    config = Settings(
        _env_file=None,
        TAVILY_API_KEY="tvly-test-key",
        WEB_SEARCH_ENABLED=True,
    )
    tool_adapter = WebSearchTool(config=config)
    tool = tool_adapter.as_tool()

    assert tool is not None
    assert tool.name == "web_search"
    assert tool.response_format == "content"


def test_web_search_tool_returns_formatted_results(monkeypatch) -> None:
    """Search results are formatted as indexed plain text."""

    from unittest.mock import patch

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    fake_response = {
        "results": [
            {
                "title": "Test Title",
                "url": "https://example.com",
                "content": "This is a test result.",
                "score": 0.95,
            }
        ]
    }

    fake_client = MagicMock()
    fake_client.search.return_value = fake_response

    with patch(
        "app.agent.tools.web_search_tool.TavilyClient",
        return_value=fake_client,
    ):
        config = Settings(
            _env_file=None,
            TAVILY_API_KEY="tvly-test-key",
            WEB_SEARCH_ENABLED=True,
        )
        tool_adapter = WebSearchTool(config=config)
        tool = tool_adapter.as_tool()

        output = tool.invoke({"query": "test query"})

        assert "[1] Test Title" in output
        assert "This is a test result." in output
        assert "https://example.com" in output


def test_web_search_tool_handles_api_error(monkeypatch) -> None:
    """Return a graceful fallback message when the search API fails."""

    from unittest.mock import patch

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    fake_client = MagicMock()
    fake_client.search.side_effect = RuntimeError("API down")

    with patch(
        "app.agent.tools.web_search_tool.TavilyClient",
        return_value=fake_client,
    ):
        config = Settings(
            _env_file=None,
            TAVILY_API_KEY="tvly-test-key",
            WEB_SEARCH_ENABLED=True,
        )
        tool_adapter = WebSearchTool(config=config)
        tool = tool_adapter.as_tool()

        output = tool.invoke({"query": "test query"})

        assert "temporarily unavailable" in output


def test_web_search_tool_handles_empty_results(monkeypatch) -> None:
    """Return a no-results message when Tavily returns nothing."""

    from unittest.mock import patch

    from app.config import Settings
    from app.agent.tools import WebSearchTool

    fake_client = MagicMock()
    fake_client.search.return_value = {"results": []}

    with patch(
        "app.agent.tools.web_search_tool.TavilyClient",
        return_value=fake_client,
    ):
        config = Settings(
            _env_file=None,
            TAVILY_API_KEY="tvly-test-key",
            WEB_SEARCH_ENABLED=True,
        )
        tool_adapter = WebSearchTool(config=config)
        tool = tool_adapter.as_tool()

        output = tool.invoke({"query": "test query"})

        assert "No relevant web results found" in output
