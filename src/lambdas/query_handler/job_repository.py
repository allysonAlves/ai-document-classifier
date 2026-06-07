import base64
import json


class JobRepository:
    def __init__(self, table):
        self._table = table

    def get(self, job_id: str) -> dict | None:
        response = self._table.get_item(Key={"job_id": job_id})
        return response.get("Item")

    def list(self, scan_kwargs: dict) -> tuple[list, dict | None]:
        response = self._table.scan(**scan_kwargs)
        return response.get("Items", []), response.get("LastEvaluatedKey")

    @staticmethod
    def encode_next_token(last_evaluated_key: dict) -> str:
        return base64.b64encode(json.dumps(last_evaluated_key).encode()).decode()

    @staticmethod
    def decode_next_token(token: str) -> dict:
        return json.loads(base64.b64decode(token))
