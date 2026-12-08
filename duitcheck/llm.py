"""LLM client for DuitCheck.

The resource uses the Foundry OpenAI-compatible v1 surface:

    base_url = https://<resource>.services.ai.azure.com/openai/v1
    model    = the deployment name (gpt-5-mini)
    auth     = API key (Bearer), no api-version

So a plain ChatOpenAI works; no AzureChatOpenAI / OPENAI_API_VERSION needed.
"""

from functools import lru_cache

from langchain_openai import ChatOpenAI

from . import config


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=config.require("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME"),
        base_url=config.require("AZURE_OPENAI_BASE_URL"),
        api_key=config.require("AZURE_OPENAI_API_KEY"),
        timeout=120,
        max_retries=2,
    )
