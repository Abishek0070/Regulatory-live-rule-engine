"""Validated, centralized operational settings for REA."""
from pydantic import BaseModel, ConfigDict, Field, SecretStr, AliasChoices
from .acceptance import TestAcceptancePolicy
from .sandbox import SandboxLimits
from .backtesting import BacktestPolicy
from .retrieval import RetrievalSettings
from .context_security import SensitiveFieldPolicy


class ProviderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adapter: str = "openai-compatible"
    model: str = ""
    endpoint: str = ""
    api_key: SecretStr | None = None
    api_version: str = "2024-10-21"
    anthropic_version: str = "2023-06-01"
    max_output_tokens: int = Field(default=4096, ge=1)
    timeout_seconds: float = Field(default=120, gt=0)
    temperature: float = Field(default=0, ge=0, le=2)


class AcceptanceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_pass_ratio: float = Field(default=1.0, ge=0, le=1)
    require_decisions: bool = True
    require_actions: bool = True
    require_boundary_coverage: bool = True


class ReaSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: ProviderSettings = Field(default_factory=ProviderSettings)
    workers: int = Field(default=2, ge=1, le=64)
    max_internal_repairs: int = Field(default=5, ge=0, le=50, validation_alias=AliasChoices("max_internal_repairs", "repair_attempts"))
    structured_output_retries: int = Field(default=1, ge=0, le=10)
    human_rejection_limit: int = Field(default=3, ge=0, le=50)
    max_test_cases: int = Field(default=100, ge=1)
    context_character_budget: int = Field(default=40000, ge=1000)
    prompt_version: str = Field(default="v1", pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    output_bucket: str = Field(default="ara-handoff", pattern=r"^[a-z0-9][a-z0-9_-]{0,62}$")
    storage_timeout_seconds: float = Field(default=30, gt=0)
    acceptance: AcceptanceSettings = Field(default_factory=AcceptanceSettings)
    test_policy: TestAcceptancePolicy = Field(default_factory=TestAcceptancePolicy)
    sandbox: SandboxLimits = Field(default_factory=SandboxLimits)
    backtest_policy: BacktestPolicy = Field(default_factory=BacktestPolicy)
    retrieval: RetrievalSettings = Field(default_factory=RetrievalSettings)
    security: SensitiveFieldPolicy = Field(default_factory=SensitiveFieldPolicy)

    @property
    def repair_attempts(self):
        """Compatibility alias: repairs AFTER one initial draft generation."""
        return self.max_internal_repairs

    @classmethod
    def from_env(cls, environ=None):
        import os
        env = os.environ if environ is None else environ
        if env.get("REA_SETTINGS_JSON"):
            return cls.model_validate_json(env["REA_SETTINGS_JSON"])
        defaults = cls()
        adapter = env.get("REA_LLM_PROVIDER", defaults.provider.adapter)
        key = env.get("REA_LLM_KEY")
        return cls(provider=ProviderSettings(adapter=adapter,
            model=env.get("REA_LLM_MODEL", defaults.provider.model), endpoint=env.get("REA_LLM_ENDPOINT", defaults.provider.endpoint),
            api_key=SecretStr(key) if key else None),
            workers=int(env.get("REA_WORKERS", defaults.workers)),
            max_internal_repairs=int(env.get("REA_MAX_INTERNAL_REPAIRS", env.get("REA_REPAIR_RETRIES", str(cls.model_fields["max_internal_repairs"].default)))),
            structured_output_retries=int(env.get("REA_STRUCTURED_OUTPUT_RETRIES", defaults.structured_output_retries)),
            human_rejection_limit=int(env.get("REA_HUMAN_REJECTION_LIMIT", defaults.human_rejection_limit)),
            max_test_cases=int(env.get("REA_MAX_TEST_CASES", defaults.max_test_cases)),
            context_character_budget=int(env.get("REA_CONTEXT_CHARACTER_BUDGET", defaults.context_character_budget)),
            output_bucket=env.get("REA_OUTPUT_BUCKET", cls.model_fields["output_bucket"].default),
            prompt_version=env.get("REA_PROMPT_VERSION", cls.model_fields["prompt_version"].default))
