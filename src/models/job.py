from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Job(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    job_id: str = Field(default_factory=lambda: str(uuid4()))
    status: JobStatus = JobStatus.PENDING
    s3_key: str
    filename: str
    mime_type: str
    file_size_bytes: int
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Preenchido pelo processor
    category: str | None = None
    confidence: float | None = None
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    ocr_provider: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    cost_usd: Decimal | None = None
    cost_breakdown: dict[str, str] = Field(default_factory=dict)
    result_s3_key: str | None = None
    error_message: str | None = None

    def to_dynamo_item(self) -> dict:
        """Serializa para um dict compatível com DynamoDB (sem None, datetime como ISO string)."""
        data = self.model_dump()
        data["created_at"] = data["created_at"].isoformat()
        data["updated_at"] = data["updated_at"].isoformat()
        return {k: v for k, v in data.items() if v is not None}
