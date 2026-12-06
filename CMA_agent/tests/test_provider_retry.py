from google.genai.errors import APIError
from httpx2 import ConnectError
from unittest.mock import Mock
import pytest
from app import provider_retry


def test_daily_quota_stops_immediately():
    call=Mock(side_effect=APIError(429,{"error":{"message":"quota PerDay exhausted"}}))
    with pytest.raises(provider_retry.ProviderUnavailable,match="resets"):
        provider_retry.generate_with_retry(call)
    assert call.call_count==1


def test_transient_retry_budget(monkeypatch):
    monkeypatch.setattr(provider_retry,"sleep",lambda _:None)
    call=Mock(side_effect=APIError(503,{"error":{"message":"busy"}}))
    with pytest.raises(provider_retry.ProviderUnavailable,match="three attempts"):
        provider_retry.generate_with_retry(call)
    assert call.call_count==3


def test_genai_transport_retry_has_safe_network_reason(monkeypatch):
    monkeypatch.setattr(provider_retry,"sleep",lambda _:None)
    call=Mock(side_effect=ConnectError("local socket blocked"))
    with pytest.raises(provider_retry.ProviderUnavailable) as error:
        provider_retry.generate_with_retry(call)
    assert error.value.code == 'PROVIDER_NETWORK_ERROR'
    assert 'local socket blocked' not in str(error.value)
    assert call.call_count == 3
