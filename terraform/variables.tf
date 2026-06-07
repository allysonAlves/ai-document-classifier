variable "use_localstack" {
  type        = bool
  default     = true
  description = "Se true, aponta para LocalStack. Se false, aponta para AWS real."
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "ai-doc-classifier"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "llm_provider" {
  type    = string
  default = "ollama"
}

variable "ocr_provider" {
  type    = string
  default = "mock"
}

variable "ollama_url" {
  type    = string
  default = "http://ollama:11434"
}

variable "anthropic_api_key" {
  type        = string
  default     = ""
  description = "Anthropic API key. Obrigatório quando llm_provider=claude."
  sensitive   = true
}
