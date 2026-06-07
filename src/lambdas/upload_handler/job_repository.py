from src.models.job import Job


class JobRepository:
    def __init__(self, table):
        self._table = table

    def create(self, job: Job) -> None:
        self._table.put_item(Item=job.to_dynamo_item())
