"""Bound provider retries and keep provider response bodies out of task results."""
from time import sleep
from google.genai.errors import APIError
from httpx2 import RequestError as GenAIRequestError


class ProviderUnavailable(RuntimeError):
    def __init__(self, message, code="PROVIDER_UNAVAILABLE"):
        super().__init__(message)
        self.code = code


def generate_with_retry(generate):
    for attempt in range(3):
        try:
            return generate()
        except APIError as exc:
            details = str(exc).lower()
            if exc.code == 429:
                daily = any(marker in details for marker in ("perday", "per_day", "per day", "daily"))
                short_window = any(marker in details for marker in ("perminute", "per_minute", "per minute", "rate limit"))
                if daily or not short_window:
                    raise ProviderUnavailable("Gemini quota exhausted. Retry after the quota resets.",
                                              code="PROVIDER_QUOTA_EXHAUSTED") from None
            elif exc.code not in (500, 502, 503, 504):
                raise
            if attempt == 2:
                raise ProviderUnavailable("Gemini temporarily unavailable after three attempts.",
                                          code="PROVIDER_API_UNAVAILABLE") from None
            sleep(2 ** attempt)
        except GenAIRequestError:
            if attempt == 2:
                raise ProviderUnavailable("Gemini network connection failed after three attempts.",
                                          code="PROVIDER_NETWORK_ERROR") from None
            sleep(2 ** attempt)
