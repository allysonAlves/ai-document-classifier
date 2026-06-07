output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}

output "documents_bucket" {
  value = aws_s3_bucket.documents.bucket
}

output "results_bucket" {
  value = aws_s3_bucket.results.bucket
}

output "jobs_table" {
  value = aws_dynamodb_table.jobs.name
}

output "processing_queue_url" {
  value = aws_sqs_queue.processing.url
}

output "job_complete_topic_arn" {
  value = aws_sns_topic.job_complete.arn
}
