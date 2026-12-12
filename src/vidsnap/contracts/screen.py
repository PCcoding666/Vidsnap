"""Portable, additive screen readings for local agents. No paths to input media."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, model_validator

from vidsnap.contracts.models import StrictModel

_CREDENTIAL = re.compile(
    r"(?i)(?:api[ _-]?key|password|secret|token|authorization|cookie|密码|密钥)\s*[:=]"
    r"|(?:^|\s)(?:bearer\s+|sk-[\w-]{10,}|gh[pousr]_[\w-]{10,})"
)


def sensitive_line(value: str) -> bool:
    return bool(_CREDENTIAL.search(value))


ScreenStatus = Literal["match", "conflict", "changed", "review", "unseen"]


class ScreenCitation(StrictModel):
    """One OCR line with the exact sampled frame that supplied it."""

    evidence_id: str = Field(pattern=r"^frame-[0-9]{3}$")
    seconds: float = Field(ge=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=500)
    image: str | None = Field(pattern=r"^images/frame-[0-9]{3}\.jpg$")


class ScreenStep(StrictModel):
    step: str = Field(min_length=1, max_length=500)
    status: ScreenStatus
    citations: list[ScreenCitation] = Field(max_length=3)


class ScreenReport(StrictModel):
    schema_version: Literal["vidsnap.screen/v1"] = "vidsnap.screen/v1"
    synthetic: bool = False
    frame_count: int = Field(ge=0, le=96)
    steps: list[ScreenStep] = Field(min_length=1, max_length=100)

    all_matched: bool

    @model_validator(mode="after")
    def consistent_verdict(self) -> ScreenReport:
        if self.all_matched != all(row.status == "match" for row in self.steps):
            raise ValueError("Verdict must agree with every setting")
        for row in self.steps:
            if (row.status == "unseen") != (not row.citations):
                raise ValueError("Only unseen steps can omit citations")
            for cite in row.citations:
                expected = None if self.synthetic else f"images/{cite.evidence_id}.jpg"
                if cite.image != expected:
                    raise ValueError("Citation image must match its frame")
        return self
