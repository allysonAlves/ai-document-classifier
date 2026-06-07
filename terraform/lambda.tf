data "archive_file" "lambda_package" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/../builds/lambda.zip"
}

locals {
  lambda_runtime = "python3.12"
  lambda_timeout = 300

  lambda_env = {
    LLM_PROVIDER           = var.llm_provider
    OCR_PROVIDER           = var.ocr_provider
    OLLAMA_URL             = var.ollama_url
    DOCUMENTS_BUCKET       = aws_s3_bucket.documents.bucket
    RESULTS_BUCKET         = aws_s3_bucket.results.bucket
    JOBS_TABLE             = aws_dynamodb_table.jobs.name
    PROCESSING_QUEUE_URL   = aws_sqs_queue.processing.url
    JOB_COMPLETE_TOPIC_ARN = aws_sns_topic.job_complete.arn
    ANTHROPIC_API_KEY      = var.anthropic_api_key
  }
}

resource "aws_lambda_function" "upload_handler" {
  function_name    = "${var.project_name}-upload-handler-${var.environment}"
  role             = aws_iam_role.upload_handler.arn
  filename         = data.archive_file.lambda_package.output_path
  source_code_hash = data.archive_file.lambda_package.output_base64sha256
  runtime          = local.lambda_runtime
  handler          = "lambdas.upload_handler.handler.handler"
  timeout          = local.lambda_timeout

  environment {
    variables = local.lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.upload_handler]
}

resource "aws_lambda_function" "processor" {
  function_name    = "${var.project_name}-processor-${var.environment}"
  role             = aws_iam_role.processor.arn
  filename         = data.archive_file.lambda_package.output_path
  source_code_hash = data.archive_file.lambda_package.output_base64sha256
  runtime          = local.lambda_runtime
  handler          = "lambdas.processor.handler.handler"
  timeout          = local.lambda_timeout

  environment {
    variables = local.lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.processor]
}

resource "aws_lambda_function" "query_handler" {
  function_name    = "${var.project_name}-query-handler-${var.environment}"
  role             = aws_iam_role.query_handler.arn
  filename         = data.archive_file.lambda_package.output_path
  source_code_hash = data.archive_file.lambda_package.output_base64sha256
  runtime          = local.lambda_runtime
  handler          = "lambdas.query_handler.handler.handler"
  timeout          = local.lambda_timeout

  environment {
    variables = local.lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.query_handler]
}

resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn = aws_sqs_queue.processing.arn
  function_name    = aws_lambda_function.processor.arn
  batch_size       = 1
  enabled          = true
}
