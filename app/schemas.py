from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    capability_doc: str = Field(
        min_length=1,
        description="The baseline company's product/capability document (pasted text).",
    )
    domain: str | None = None


class RunCreate(BaseModel):
    baseline_company_id: str
    competitors: list[str] = Field(min_length=1, max_length=3)

    @field_validator("competitors")
    @classmethod
    def _clean_competitors(cls, v: list[str]) -> list[str]:
        names = [c.strip() for c in v if c and c.strip()]
        if not (1 <= len(names) <= 3):
            raise ValueError("provide between 1 and 3 non-empty competitor names")
        return names
