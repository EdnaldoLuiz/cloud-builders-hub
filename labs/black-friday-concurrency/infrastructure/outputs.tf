output "account_id" {
  value = var.expected_account_id
}

output "region" {
  value = var.region
}

output "lab_name" {
  value = var.lab_name
}

output "products_table_name" {
  value = aws_dynamodb_table.lab["products"].name
}

output "orders_table_name" {
  value = aws_dynamodb_table.lab["orders"].name
}

output "assets_bucket_name" {
  value = aws_s3_bucket.assets.bucket
}

output "instance_ids" {
  value = [for name in sort(tolist(local.instance_names)) : aws_instance.app[name].id]
}

output "root_volume_ids" {
  value = [for name in sort(tolist(local.instance_names)) : aws_instance.app[name].root_block_device[0].volume_id]
}

output "instance_role_arn" {
  value = aws_iam_role.app.arn
}

output "local_app_policy_arn" {
  value = aws_iam_policy.local_app.arn
}

output "vpc_id" {
  value = aws_vpc.lab.id
}

output "subnet_id" {
  value = aws_subnet.public.id
}

output "security_group_id" {
  value = aws_security_group.app.id
}

output "ami_id" {
  value = data.aws_ami.al2023.id
}
