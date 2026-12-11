from pydantic import BaseModel, ConfigDict, Field, field_validator


class OrderInsightsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1000)
    highlights: list[str] = Field(min_length=1, max_length=5)
    suggestions: list[str] = Field(min_length=1, max_length=5)

    @field_validator("summary")
    @classmethod
    def normalize_summary(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Summary cannot be blank")
        return value

    @field_validator("highlights", "suggestions")
    @classmethod
    def normalize_text_items(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Insight entries cannot be blank")
        return normalized
