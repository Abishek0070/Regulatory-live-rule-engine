"""Provider request conventions shared by the agents' chat-completions clients.

Agents talk either directly to OpenRouter or to an OpenAI-compatible gateway
(such as a LiteLLM proxy) that translates OpenAI request fields for the
provider behind it. The style decides which field names a request uses.
"""
import os
from urllib.parse import urlsplit

API_STYLES = {"openrouter", "openai"}
REASONING_LEVELS = {"none", "minimal", "low", "medium", "high"}


class SettingError(ValueError):
    pass


def api_style(variable, endpoint):
    """The request style named by `variable`, or detected from the endpoint host when unset."""
    style = os.getenv(variable) or None
    if style is None:
        return "openrouter" if urlsplit(endpoint or "").hostname == "openrouter.ai" else "openai"
    if style not in API_STYLES:
        raise SettingError(f"{variable} must be one of " + ", ".join(sorted(API_STYLES)))
    return style


def reasoning_level(variable):
    """A reasoning effort from `variable`; None (unset) keeps the provider default."""
    level = os.getenv(variable) or None
    if level is not None and level not in REASONING_LEVELS:
        raise SettingError(f"{variable} must be one of " + ", ".join(sorted(REASONING_LEVELS)))
    return level


def reasoning_options(style, level):
    """Request fields that set the reasoning effort for the given style."""
    if level is None:
        return {}
    if style == "openrouter":
        return {"reasoning": {"enabled": False} if level == "none" else {"effort": level}}
    return {"reasoning_effort": level}
