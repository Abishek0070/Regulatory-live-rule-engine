import json
from types import SimpleNamespace

import pytest

from app import ria_normalization


OBLIGATION = {
    "obligation_id": "OB-1", "statement": "Maintain a documented register.",
    "deadline": None, "potential_change": {"area": "operations", "action": "Assess", "system": "Archive"},
    "citation": {"quote": "Maintain a documented register.", "page": 1},
}
DOCUMENT = {"regulator": "Example Authority", "source_url": "https://example.invalid/notice"}


def provider(monkeypatch, payload):
    class Client:
        def __init__(self, **kwargs):
            self.models = SimpleNamespace(generate_content=lambda **kwargs: SimpleNamespace(text=payload))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setenv("GEMINI_MODEL", "unit-model")
    monkeypatch.setenv("GOOGLE_API_KEY", "unit-only")
    monkeypatch.setattr(ria_normalization.genai, "Client", Client)


def normalized(**overrides):
    return json.dumps({"requirement_type": "OPERATIONAL_CONTROL",
                       "extraction_confidence": "HIGH", "normalization_status": "COMPLETE",
                       **overrides})


def test_normalization_keeps_source_metadata_and_unknowns(monkeypatch):
    provider(monkeypatch, normalized())
    result = ria_normalization.normalize(OBLIGATION, DOCUMENT)
    assert result.obligation_id == "OB-1"
    assert result.deadline is None
    assert result.effective_date is None
    assert result.regulator == DOCUMENT["regulator"]
    assert result.source_evidence == OBLIGATION["citation"]


@pytest.mark.parametrize("payload", [
    "{broken", normalized(conditions=[{"field": "x", "operator": "EQ", "value": 1,
                                      "source_excerpt": "invented"}]),
    normalized(effective_date="2027-04-01"),
    normalized(related_obligations=["unknown"]),
    normalized(required_action="BLOCK", action_excerpt="invented"),
])
def test_invalid_or_ungrounded_normalization_is_rejected(monkeypatch, payload):
    provider(monkeypatch, payload)
    with pytest.raises(ValueError):
        ria_normalization.normalize(OBLIGATION, DOCUMENT)


def test_provider_unavailable_is_reported_without_a_model_conclusion(monkeypatch):
    from app.provider_retry import ProviderUnavailable
    provider(monkeypatch, normalized())
    def unavailable(_):
        raise ProviderUnavailable("Provider unavailable")
    monkeypatch.setattr(ria_normalization, "generate_with_retry", unavailable)
    with pytest.raises(ProviderUnavailable):
        ria_normalization.normalize(OBLIGATION, DOCUMENT)


def test_fully_grounded_structured_development_input_skips_provider(monkeypatch):
    statement = ('Fictional development obligation. Regulatory domain: KYC. '
        'Applicable entity: BANK. Applicable operation: IDENTITY_VERIFICATION. '
        'Applicability: FICTIONAL_BANK_DEVELOPMENT. Required action: MAINTAIN. '
        'Effective date: 2026-01-01. Condition: dev.kyc.01.implemented EQ true.')
    obligation = {'obligation_id': 'TEST-1', 'statement': statement,
                  'requirement_type': 'POLICY_REQUIREMENT',
                  'conditions': [{'field': 'dev.kyc.01.implemented', 'operator': 'EQ', 'value': True}]}
    document = {'regulator': 'Fictional Development Authority',
                'source_url': 'https://example.invalid/prism-cma-development/test'}
    monkeypatch.setattr(ria_normalization.genai, 'Client', lambda **kwargs: pytest.fail('Provider called'))
    result = ria_normalization.normalize(obligation, document)
    assert result.normalization_status == 'COMPLETE'
    assert result.conditions[0].source_excerpt in statement
    obligation['conditions'][0]['value'] = False
    with pytest.raises(ValueError, match='disagrees'):
        ria_normalization.normalize(obligation, document)
