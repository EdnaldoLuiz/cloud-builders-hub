# Offline contract checks. No real provider calls or cloud resources.
mock_provider "aws" {}

variables {
  expected_account_id = "123456789012"
  operator_profile    = "synthetic-test"
  region              = "us-east-1"
  lab_name            = "drop-lab"
  owner               = "test-owner"
  bucket_suffix       = "0123456789abcdef"
  ami_id              = "ami-0123456789abcdef0"
  availability_zone   = "us-east-1a"
}

run "approved_scope" {
  command = plan

  assert {
    condition     = aws_iam_role.app.permissions_boundary == "arn:aws:iam::123456789012:policy/drop-lab-ec2-boundary"
    error_message = "EC2 runtime must use the separately managed boundary."
  }

  assert {
    condition     = length(aws_instance.app) == 2
    error_message = "Exactly two application hosts are required."
  }

  assert {
    condition = alltrue([
      for instance in aws_instance.app :
      instance.instance_type == "t4g.small" &&
      instance.associate_public_ip_address &&
      !instance.monitoring &&
      instance.credit_specification[0].cpu_credits == "standard" &&
      instance.metadata_options[0].http_tokens == "required"
    ])
    error_message = "Unexpected compute configuration."
  }

  assert {
    condition = alltrue([
      for instance in aws_instance.app :
      alltrue([for volume in instance.root_block_device :
        volume.volume_type == "gp3" && volume.volume_size == 8 &&
        volume.encrypted && volume.delete_on_termination
      ])
    ])
    error_message = "Unexpected root volume configuration."
  }

  assert {
    condition     = aws_dynamodb_table.lab["products"].hash_key == "productId" && aws_dynamodb_table.lab["orders"].hash_key == "orderId"
    error_message = "Incorrect table partition keys."
  }

  assert {
    condition = alltrue([
      for table in aws_dynamodb_table.lab :
      table.billing_mode == "PAY_PER_REQUEST" && table.table_class == "STANDARD" &&
      !table.deletion_protection_enabled && !table.stream_enabled
    ])
    error_message = "Unexpected DynamoDB capacity or lifecycle configuration."
  }

  assert {
    condition     = aws_s3_bucket.assets.bucket == "drop-lab-assets-0123456789abcdef" && !aws_s3_bucket.assets.force_destroy
    error_message = "Bucket must have a dedicated name and guarded deletion."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.assets.block_public_acls &&
      aws_s3_bucket_public_access_block.assets.ignore_public_acls &&
      aws_s3_bucket_public_access_block.assets.block_public_policy &&
      aws_s3_bucket_public_access_block.assets.restrict_public_buckets
    )
    error_message = "S3 public access must be blocked."
  }

  assert {
    condition     = aws_vpc_security_group_egress_rule.https.ip_protocol == "tcp" && aws_vpc_security_group_egress_rule.https.from_port == 443 && aws_vpc_security_group_egress_rule.https.to_port == 443
    error_message = "Only outbound HTTPS is expected."
  }

  assert {
    condition     = output.account_id == "123456789012" && output.region == "us-east-1" && output.lab_name == "drop-lab"
    error_message = "Identity output contract changed."
  }

  assert {
    condition     = output.products_table_name == "drop-lab-products" && output.orders_table_name == "drop-lab-orders"
    error_message = "Fixture table output contract changed."
  }
}

run "reject_other_region" {
  command = plan

  variables {
    region = "sa-east-1"
  }

  expect_failures = [var.region]
}

run "reject_invalid_account" {
  command = plan

  variables {
    expected_account_id = "123"
  }

  expect_failures = [var.expected_account_id]
}
