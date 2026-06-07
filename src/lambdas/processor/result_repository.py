import json
from datetime import UTC, datetime

from src.providers.base import ClassificationResult, OCRResult


class ResultRepository:
    """Encapsula persistência do resultado de classificação no S3 e DynamoDB."""

    def __init__(self, s3_client, dynamodb_table, results_bucket: str):
        self._s3 = s3_client
        self._table = dynamodb_table
        self._results_bucket = results_bucket

    def save(
        self,
        job_id: str,
        classification: ClassificationResult,
        ocr_result: OCRResult,
    ) -> str:
        """Salva resultado no S3 e atualiza DynamoDB. Retorna o S3 key do resultado."""
        result_s3_key = f"results/{job_id}/classification.json"
        total_cost = classification.cost_usd + ocr_result.cost_usd

        payload = {
            "job_id": job_id,
            "category": classification.category,
            "confidence": classification.confidence,
            "extracted_fields": classification.extracted_fields,
            "ocr_provider": ocr_result.provider,
            "llm_provider": classification.provider,
            "llm_model": classification.model,
            "cost_usd": str(total_cost),
            "raw_llm_response": classification.raw_response,
            "prompt_version": classification.prompt_version,
            "classified_at": datetime.now(UTC).isoformat(),
        }
        self._s3.put_object(
            Bucket=self._results_bucket,
            Key=result_s3_key,
            Body=json.dumps(payload),
            ContentType="application/json",
        )

        now = datetime.now(UTC).isoformat()
        self._table.update_item(
            Key={"job_id": job_id},
            UpdateExpression=(
                "SET #s = :s, category = :cat, confidence = :conf, "
                "extracted_fields = :ef, ocr_provider = :ocr, "
                "llm_provider = :llm, llm_model = :model, "
                "cost_usd = :cost, result_s3_key = :rkey, updated_at = :u"
            ),
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":s": "completed",
                ":cat": classification.category,
                ":conf": str(classification.confidence),
                ":ef": classification.extracted_fields,
                ":ocr": ocr_result.provider,
                ":llm": classification.provider,
                ":model": classification.model,
                ":cost": str(total_cost),
                ":rkey": result_s3_key,
                ":u": now,
            },
        )
        return result_s3_key
