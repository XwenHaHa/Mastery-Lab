from pydantic import BaseModel, Field, field_validator


class WebImportRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("网页 URL 不能为空")
        return value
