mock_provider "aws" {}

variables {
  expected_account_id     = "123456789012"
  bootstrap_principal_arn = "arn:aws:iam::123456789012:user/test-admin"
}

run "dedicated_roles" {
  command = plan

  assert {
    condition     = aws_iam_role.operator.name == "drop-lab-operator" && aws_iam_role.app.name == "drop-lab-app"
    error_message = "Unexpected role identities."
  }

  assert {
    condition     = aws_iam_role.operator.max_session_duration == 3600 && aws_iam_role.app.max_session_duration == 3600
    error_message = "Expected one-hour maximum sessions."
  }

  assert {
    condition     = jsondecode(aws_iam_role.operator.assume_role_policy).Statement[0].Principal.AWS == var.bootstrap_principal_arn
    error_message = "Trust must identify only the selected user."
  }

  assert {
    condition = anytrue([
      for statement in local.operator_ec2.Statement :
      try(statement.Action == "ec2:AuthorizeSecurityGroupEgress" &&
        statement.Resource == "arn:aws:ec2:us-east-1:${var.expected_account_id}:security-group-rule/*" &&
        statement.Condition.StringEquals["aws:RequestTag/Project"] == "black-friday-experiment" &&
        statement.Condition.StringEquals["aws:RequestTag/Environment"] == "lab" &&
        statement.Condition.StringEquals["aws:RequestTag/ManagedBy"] == "terraform", false)
    ])
    error_message = "New tagged egress rules require request-tag authorization."
  }

  assert {
    condition = anytrue([
      for statement in local.operator_policy.Statement :
      try(contains(tolist(statement.Action), "s3:GetAccelerateConfiguration") &&
        contains(tolist(statement.Action), "s3:ListTagsForResource") &&
        contains(tolist(statement.Action), "s3:TagResource") &&
        contains(tolist(statement.Action), "s3:UntagResource") &&
        statement.Condition.StringEquals["s3:ResourceAccount"] == var.expected_account_id, false)
    ])
    error_message = "Bucket configuration and tagging permissions must remain account scoped."
  }

  assert {
    condition     = length(jsonencode(local.operator_policy)) <= 10240
    error_message = "Operator inline policy exceeds IAM limit."
  }

  assert {
    condition     = length(jsonencode(local.operator_ec2)) <= 6144 && length(jsonencode(local.ec2_boundary)) <= 6144 && length(jsonencode(local.app_boundary)) <= 6144
    error_message = "Managed policy exceeds IAM limit."
  }
}
