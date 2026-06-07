import os
import pathlib

import boto3
import pytest
from moto import mock_aws

from src.providers.fake import FakeLLMProvider, FakeOCRProvider

FIXTURES_DIR = pathlib.Path(__file__).parent / "fixtures"


@pytest.fixture
def fake_llm_provider():
    return FakeLLMProvider()


@pytest.fixture
def fake_ocr_provider():
    return FakeOCRProvider()


@pytest.fixture
def nota_fiscal_text():
    path = FIXTURES_DIR / "nota_fiscal_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "NOTA FISCAL ELETRÔNICA Número: 000123456 CNPJ: 12.345.678/0001-99 Valor Total: R$ 3.300,00"


@pytest.fixture
def contrato_text():
    path = FIXTURES_DIR / "contrato_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "CONTRATO DE PRESTAÇÃO DE SERVIÇOS entre as partes A e B, valor R$ 10.000,00."


@pytest.fixture
def comprovante_text():
    path = FIXTURES_DIR / "comprovante_pagamento_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "COMPROVANTE DE PAGAMENTO PIX R$ 3.300,00 para Tech Solutions Ltda"


@pytest.fixture
def identidade_text():
    path = FIXTURES_DIR / "identidade_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "CARTEIRA DE IDENTIDADE Nome: João Silva CPF: 123.456.789-00"


@pytest.fixture
def extrato_text():
    path = FIXTURES_DIR / "extrato_bancario_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "EXTRATO BANCÁRIO Banco do Brasil Conta: 56789-0 Saldo: R$ 8.493,30"


@pytest.fixture(scope="function")
def aws_credentials():
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    yield
    for key in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SECURITY_TOKEN",
                "AWS_SESSION_TOKEN", "AWS_DEFAULT_REGION"]:
        os.environ.pop(key, None)


@pytest.fixture(scope="function")
def mock_s3(aws_credentials):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="test-documents")
        client.create_bucket(Bucket="test-results")
        yield client


@pytest.fixture(scope="function")
def mock_dynamodb(aws_credentials):
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName="test-jobs",
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield boto3.resource("dynamodb", region_name="us-east-1").Table("test-jobs")


@pytest.fixture(scope="function")
def mock_sqs(aws_credentials):
    with mock_aws():
        client = boto3.client("sqs", region_name="us-east-1")
        queue = client.create_queue(QueueName="test-processing")
        yield client, queue["QueueUrl"]
