"""Shared FastAPI dependency providers for API route modules."""

from app.agent.campus_agent import CampusAgent, campus_agent
from app.services.index_service import IndexService, index_service


def get_campus_agent() -> CampusAgent:
    """Return the application-level campus agent singleton."""

    return campus_agent


def get_index_service() -> IndexService:
    """Return the index service singleton used by knowledge routes."""

    return index_service
