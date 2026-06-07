resource "aws_cloudwatch_log_group" "upload_handler" {
  name              = "/aws/lambda/${var.project_name}-upload-handler-${var.environment}"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${var.project_name}-processor-${var.environment}"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "query_handler" {
  name              = "/aws/lambda/${var.project_name}-query-handler-${var.environment}"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "api_gateway" {
  name              = "/aws/apigateway/${var.project_name}-${var.environment}"
  retention_in_days = 14
}

resource "aws_cloudwatch_metric_alarm" "processor_dlq" {
  alarm_name          = "${var.project_name}-processor-dlq-not-empty-${var.environment}"
  alarm_description   = "Mensagens na DLQ indicam falhas de processamento"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300
  statistic           = "Sum"
  threshold           = 0

  dimensions = {
    QueueName = aws_sqs_queue.processing_dlq.name
  }
}
