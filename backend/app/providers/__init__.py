"""Router factory. The supervisor depends only on the Router protocol, so the model vendor is swappable."""

from ..config import Settings
from .base import Router
from .fixture import FixtureRouter


def build_router(settings: Settings) -> Router:
    if settings.provider == "azure":
        from .azure_openai import AzureOpenAIRouter

        return AzureOpenAIRouter(
            endpoint=settings.azure_endpoint,
            deployment=settings.azure_chat_deployment,
            api_version=settings.azure_api_version,
            api_key=settings.azure_api_key,
        )
    return FixtureRouter()
