provider "aws" {
  region              = var.region
  profile             = var.operator_profile
  allowed_account_ids = [var.expected_account_id]

  default_tags {
    tags = local.common_tags
  }
}

locals {
  common_tags = {
    Project     = "black-friday-experiment"
    Application = "drop"
    Environment = "lab"
    Owner       = var.owner
    ManagedBy   = "terraform"
    Repository  = "cloud-builders-hub"
    Purpose     = "educational"
    Temporary   = "true"
  }

  bucket_name = "${var.lab_name}-assets-${var.bucket_suffix}"
  tables      = {
    products = "productId"
    orders   = "orderId"
  }
  instance_names = toset(["app-01", "app-02"])
}
