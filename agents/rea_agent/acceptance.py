"""Deterministic acceptance of frozen independent tests."""
from pydantic import BaseModel, ConfigDict, Field


class TestAcceptancePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_pass_ratio: float = Field(default=1, ge=0, le=1)
    mandatory_ids: list[str] = Field(default_factory=list)
    required_coverage: list[str] = Field(default_factory=lambda: ["conditions", "decisions", "actions", "boundaries"])

    def evaluate(self, report, attempt):
        tests = report.get("tests", [])
        failed = [test["id"] for test in tests if not test["passed"]]
        passed_ids = {test["id"] for test in tests if test["passed"]}
        ratio = (len(tests) - len(failed)) / len(tests) if tests else 0
        accepted = (bool(tests) and not report.get("validation") and ratio >= self.minimum_pass_ratio
                    and set(self.mandatory_ids) <= passed_ids
                    and all(report.get("coverage", {}).get(key, False) for key in self.required_coverage))
        return {"accepted": accepted, "total": len(tests), "passed": len(tests)-len(failed),
                "failed": len(failed), "ratio": ratio, "failed_ids": failed,
                "validation_errors": report.get("validation", []), "coverage": report.get("coverage", {}),
                "attempt": attempt}
