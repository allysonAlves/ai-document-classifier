resource "aws_sns_topic" "job_complete" {
  name = "${var.project_name}-job-complete-${var.environment}"
}
