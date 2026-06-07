"""Factories and wrappers for LangChain agent runtimes."""

from __future__ import annotations

from typing import Any, Sequence

from langchain.agents import create_agent
from langchain.agents.middleware import SummarizationMiddleware

from app.agent.runtime.checkpoint_factory import CheckpointFactory
from app.config import Settings
from app.llm.chat_model_factory import ChatModelFactory


class AgentRuntime:
    """Thin wrapper around a compiled LangChain agent."""

    def __init__(self, agent: Any) -> None:
        """Store the compiled agent instance.

        Args:
            agent: Compiled agent object returned by LangChain.
        """

        self._agent = agent

    def invoke(
        self,
        state: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke the wrapped agent with a state payload.

        Args:
            state: Agent state payload passed to LangChain.
            config: Optional runtime configuration such as thread_id.

        Returns:
            The final agent state returned by LangChain.
        """

        return self._agent.invoke(state, config=config)

    def stream(
        self,
        state: dict[str, Any],
        config: dict[str, Any] | None = None,
        stream_mode: str = "values",
    ) -> Any:
        """Stream updates from the wrapped agent.

        Args:
            state: Agent state payload passed to LangChain.
            config: Optional runtime configuration such as thread_id.
            stream_mode: LangChain stream mode.

        Returns:
            An iterator of streamed agent updates.
        """

        return self._agent.stream(state, config=config, stream_mode=stream_mode)


class AgentRuntimeFactory:
    """Build LangChain agent runtimes from configured dependencies."""

    def __init__(
        self,
        config: Settings,
        model_factory: ChatModelFactory,
        checkpoint_factory: CheckpointFactory,
    ) -> None:
        """Store the components required to assemble an agent runtime.

        Args:
            config: Runtime settings loaded from environment variables.
            model_factory: Factory used to create the chat model.
            checkpoint_factory: Factory used to create the checkpoint saver.
        """

        self._config = config
        self._model_factory = model_factory
        self._checkpoint_factory = checkpoint_factory

    def build(self, tools: Sequence[object] | None = None) -> AgentRuntime:
        """Create a LangChain agent runtime.

        Args:
            tools: Optional tool collection exposed to the agent.

        Returns:
            A lightweight runtime wrapper around the compiled agent.
        """

        model = self._model_factory.build()
        middleware: list[object] = []

        if self._config.agent_summarization_enabled:
            middleware.append(
                SummarizationMiddleware(
                    model=model,
                    trigger=(
                        "tokens",
                        self._config.agent_summarization_trigger_tokens,
                    ),
                    keep=(
                        "messages",
                        self._config.agent_summarization_keep_messages,
                    ),
                )
            )

        compiled_agent = create_agent(
            model=model,
            tools=list(tools or []),
            system_prompt=self._config.agent_system_prompt,
            checkpointer=self._checkpoint_factory.build(),
            middleware=middleware,
        )
        return AgentRuntime(compiled_agent)
