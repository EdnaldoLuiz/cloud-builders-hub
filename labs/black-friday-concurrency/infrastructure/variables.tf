variable "expected_account_id" {
  description = "Explicitly authorized AWS account, supplied privately."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "Provide exactly twelve account digits."
  }
}

variable "region" {
  description = "Approved lab region."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = var.region == "us-east-1"
    error_message = "This lab is restricted to us-east-1."
  }
}

variable "operator_profile" {
  description = "Explicit named AWS CLI provisioning profile."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[A-Za-z0-9_.@+-]{1,128}$", var.operator_profile))
    error_message = "Provide a valid named operator profile."
  }
}

variable "lab_name" {
  description = "Dedicated disposable lab prefix."
  type        = string
  default     = "drop-lab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,29}$", var.lab_name)) && !endswith(var.lab_name, "-")
    error_message = "Use 2-30 lowercase letters, digits or hyphens, starting with a letter and not ending with a hyphen."
  }
}

variable "owner" {
  description = "Public owner handle, not private personal information."
  type        = string
  default     = "ednaldoluiz"

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]{1,64}$", var.owner))
    error_message = "Use a simple public owner handle."
  }
}

variable "bucket_suffix" {
  description = "Stable random 16-character lowercase hexadecimal suffix generated once by the operator."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[0-9a-f]{16}$", var.bucket_suffix))
    error_message = "Use sixteen lowercase hexadecimal characters."
  }
}

variable "ami_id" {
  description = "Explicit reviewed Amazon Linux 2023 ARM64 AMI ID; do not silently follow latest."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^ami-([0-9a-f]{8}|[0-9a-f]{17})$", var.ami_id))
    error_message = "Provide a valid regional AMI ID."
  }
}

variable "availability_zone" {
  description = "Explicit reviewed AZ with t4g.small capacity offering."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^us-east-1[a-z]$", var.availability_zone))
    error_message = "Provide an availability zone in us-east-1."
  }
}
