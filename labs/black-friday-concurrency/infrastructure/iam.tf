# The runtime is not an infrastructure operator.
resource "aws_iam_role" "app" {
  name                 = "${var.lab_name}-ec2"
  permissions_boundary = "arn:aws:iam::${var.expected_account_id}:policy/${var.lab_name}-ec2-boundary"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = { Name = "${var.lab_name}-ec2" }
}

resource "aws_iam_instance_profile" "app" {
  name = "${var.lab_name}-ec2"
  role = aws_iam_role.app.name
  tags = { Name = "${var.lab_name}-ec2" }
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

locals {
  # Shared business permissions; the local app policy omits artifact downloads.
  business_statements = [
    {
      Sid    = "ReadLabTables"
      Effect = "Allow"
      Action = ["dynamodb:DescribeTable", "dynamodb:ListTagsOfResource", "dynamodb:GetItem", "dynamodb:Scan"]
      Resource = [
        aws_dynamodb_table.lab["products"].arn,
        aws_dynamodb_table.lab["orders"].arn
      ]
    },
    {
      Sid      = "UpdateProductStock"
      Effect   = "Allow"
      Action   = ["dynamodb:UpdateItem"]
      Resource = [aws_dynamodb_table.lab["products"].arn]
    },
    {
      Sid      = "InsertOrders"
      Effect   = "Allow"
      Action   = ["dynamodb:PutItem"]
      Resource = [aws_dynamodb_table.lab["orders"].arn]
    },
    {
      Sid    = "ReadCatalogImages"
      Effect = "Allow"
      Action = ["s3:GetObject"]
      Resource = [
        for filename in ["headphones.webp", "smartwatch.webp", "keyboard.webp", "mouse.webp"] :
        "${aws_s3_bucket.assets.arn}/images/${filename}"
      ]
    }
  ]
}

resource "aws_iam_role_policy" "app" {
  name = "${var.lab_name}-runtime"
  role = aws_iam_role.app.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.business_statements, [{
      Sid      = "DownloadApplicationArtifact"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = ["${aws_s3_bucket.assets.arn}/artifacts/*"]
    }])
  })
}

# Attach this policy to an independently authorized local application identity
# during the later credential setup. Do not create users, keys or broad trust.
resource "aws_iam_policy" "local_app" {
  name        = "${var.lab_name}-local-app"
  description = "DROP lab business operations for the local managed JVMs"
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = local.business_statements
  })
  tags = { Name = "${var.lab_name}-local-app" }
}
