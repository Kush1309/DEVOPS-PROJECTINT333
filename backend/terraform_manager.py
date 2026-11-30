"""
CloudOps360 - Terraform Automation Engine
Dynamic HCL generation, validation, planning, execution, and state inspection.
"""

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("CloudOps360.Terraform")

ROOT = Path(__file__).resolve().parent.parent
TERRAFORM_DIR = ROOT / "terraform"

# Locate terraform binary
def find_terraform_bin() -> str:
    known_paths = [
        r"C:\terraform_1.15.1_windows_amd64\terraform.exe",
        r"C:\terraform\terraform.exe",
        shutil.which("terraform") or "terraform"
    ]
    for p in known_paths:
        if p and Path(p).exists():
            return str(p)
    return "terraform"

TERRAFORM_BIN = find_terraform_bin()


def run_tf_command(args: list, cwd: Path = TERRAFORM_DIR, timeout: int = 300) -> Dict[str, Any]:
    """Runs a Terraform CLI command safely and returns structured output."""
    full_cmd = [TERRAFORM_BIN] + args
    try:
        res = subprocess.run(
            full_cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False
        )
        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": res.stdout.strip(),
            "stderr": res.stderr.strip(),
            "command": " ".join(args),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": f"Terraform command timed out after {timeout}s"}
    except Exception as e:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": str(e)}


def generate_terraform_config(config: Dict[str, Any]) -> Dict[str, str]:
    """
    Generates dynamic HCL code for main.tf, variables.tf, outputs.tf
    based on user wizard selections.
    """
    region = config.get("region", "ap-south-1")
    instance_name = config.get("instance_name", "CloudOps-Node").strip() or "CloudOps-Node"
    instance_type = config.get("instance_type", "t3.micro")
    instance_count = int(config.get("instance_count", 1))
    key_name = config.get("key_name", "puppet-key")
    ami_id = config.get("ami_id", "").strip()
    env = config.get("environment", "Development")
    ssh_cidr = config.get("ssh_cidr", "0.0.0.0/0").strip() or "0.0.0.0/0"
    allow_http = bool(config.get("allow_http", True))
    allow_https = bool(config.get("allow_https", True))
    volume_size = int(config.get("volume_size", 20))
    volume_type = config.get("volume_type", "gp3")
    encrypted = bool(config.get("encrypted", True))
    subnet_id = config.get("subnet_id", "").strip()
    user_data = config.get("user_data", "").strip()

    # Default cloud-init user_data if none provided
    if not user_data:
        user_data = """#!/bin/bash
set -euo pipefail
exec > /var/log/cloud-init-output.log 2>&1

echo "=================================================="
echo " CloudOps360 Bootstrap Starting"
echo " Time: $(date)"
echo "=================================================="

apt-get update -y
apt-get install -y wget curl gnupg2 lsb-release

# Install Puppet Agent 8
CODENAME=$(lsb_release -cs)
wget -q "https://apt.puppet.com/puppet8-release-${CODENAME}.deb" -O /tmp/puppet.deb
dpkg -i /tmp/puppet.deb || true
apt-get update -y
apt-get install -y puppet-agent || true

# Install Apache2 as default base web server
apt-get install -y apache2
systemctl enable apache2
systemctl start apache2

echo "CloudOps360: Host $(hostname) initialized successfully."
"""

    # variables.tf
    variables_tf = f"""# ============================================================
# CloudOps360 - variables.tf
# Author: Kushagra (Roll No. 63) - INT333
# ============================================================

variable "aws_region" {{
  description = "AWS region for infrastructure provisioning"
  type        = string
  default     = "{region}"
}}

variable "instance_type" {{
  description = "EC2 instance type"
  type        = string
  default     = "{instance_type}"
}}

variable "instance_count" {{
  description = "Number of instances"
  type        = number
  default     = {instance_count}
}}

variable "key_name" {{
  description = "EC2 SSH Key Pair Name"
  type        = string
  default     = "{key_name}"
}}

variable "environment" {{
  description = "Deployment Environment"
  type        = string
  default     = "{env}"
}}
"""

    # main.tf
    ami_block = ""
    if ami_id:
        ami_reference = f'"{ami_id}"'
    else:
        ami_block = """# Canonical Ubuntu 22.04 LTS AMI Data Source
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}
"""
        ami_reference = "data.aws_ami.ubuntu.id"

    subnet_line = f'  subnet_id                   = "{subnet_id}"\n' if subnet_id else ""

    ingress_http = ""
    if allow_http:
        ingress_http = """
  ingress {
    description = "HTTP Inbound"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
"""

    ingress_https = ""
    if allow_https:
        ingress_https = """
  ingress {
    description = "HTTPS Inbound"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
"""

    main_tf = f"""# ============================================================
# CloudOps360 - main.tf
# Automated Cloud Infrastructure Provisioning Using Terraform
# Author: Kushagra (Roll No. 63) - INT333
# ============================================================

terraform {{
  required_version = ">= 1.0"
  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }}
  }}
}}

provider "aws" {{
  region = var.aws_region
}}

data "aws_vpc" "default" {{
  default = true
}}

{ami_block}

# Security Group
resource "aws_security_group" "cloudops_sg" {{
  name        = "{instance_name.lower()}-sg"
  description = "CloudOps360 Security Group for {instance_name}"
  vpc_id      = data.aws_vpc.default.id

  ingress {{
    description = "SSH Inbound"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["{ssh_cidr}"]
  }}
{ingress_http}{ingress_https}
  egress {{
    description = "Allow all outbound traffic"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }}

  tags = {{
    Name        = "{instance_name.lower()}-sg"
    Environment = var.environment
    ManagedBy   = "Terraform"
    Project     = "CloudOps360-INT333"
    Student     = "Kushagra-Roll63"
  }}
}}

# EC2 Instance(s)
resource "aws_instance" "app_node" {{
  count                  = var.instance_count
  ami                    = {ami_reference}
  instance_type          = var.instance_type
  key_name               = var.key_name
  vpc_security_group_ids = [aws_security_group.cloudops_sg.id]
{subnet_line}  associate_public_ip_address = true

  root_block_device {{
    volume_size           = {volume_size}
    volume_type           = "{volume_type}"
    encrypted             = {str(encrypted).lower()}
    delete_on_termination = true
  }}

  user_data = <<-EOF
{user_data}
EOF

  tags = {{
    Name        = "${{var.instance_count > 1 ? "{instance_name}-${{count.index + 1}}" : "{instance_name}"}}"
    Environment = var.environment
    Project     = "INT333-DevOps"
    Role        = "Puppet-Managed-Node"
    ManagedBy   = "Terraform"
    Student     = "Kushagra-Roll63"
  }}

  lifecycle {{
    create_before_destroy = false
  }}
}}
"""

    outputs_tf = """# ============================================================
# CloudOps360 - outputs.tf
# ============================================================

output "instance_ids" {
  description = "IDs of the provisioned EC2 instances"
  value       = aws_instance.app_node[*].id
}

output "public_ips" {
  description = "Public IP addresses for web & SSH access"
  value       = aws_instance.app_node[*].public_ip
}

output "private_ips" {
  description = "Private IP addresses inside VPC"
  value       = aws_instance.app_node[*].private_ip
}

output "security_group_id" {
  description = "ID of security group"
  value       = aws_security_group.cloudops_sg.id
}

output "website_urls" {
  description = "HTTP URLs to access deployed web services"
  value       = [for ip in aws_instance.app_node[*].public_ip : "http://${ip}"]
}
"""

    return {
        "main.tf": main_tf,
        "variables.tf": variables_tf,
        "outputs.tf": outputs_tf,
    }


def write_terraform_files(files: Dict[str, str], target_dir: Path = TERRAFORM_DIR) -> Dict[str, Any]:
    """Saves generated files to disk safely."""
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        for fname, content in files.items():
            fpath = target_dir / fname
            # Backup old file if it exists and backup doesn't
            if fpath.exists():
                bpath = target_dir / f"{fname}.bak"
                shutil.copy2(fpath, bpath)
            fpath.write_text(content, encoding="utf-8")
        return {"ok": True, "message": f"Successfully updated Terraform files in {target_dir}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def tf_init() -> Dict[str, Any]:
    return run_tf_command(["init", "-no-color"])


def tf_fmt() -> Dict[str, Any]:
    return run_tf_command(["fmt", "-no-color"])


def tf_validate() -> Dict[str, Any]:
    return run_tf_command(["validate", "-no-color"])


def tf_plan(var_args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cmd = ["plan", "-input=false", "-no-color"]
    if var_args:
        for k, v in var_args.items():
            cmd.append(f"-var={k}={v}")
    return run_tf_command(cmd, timeout=300)


def tf_apply(var_args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cmd = ["apply", "-auto-approve", "-input=false", "-no-color"]
    if var_args:
        for k, v in var_args.items():
            cmd.append(f"-var={k}={v}")
    return run_tf_command(cmd, timeout=600)


def tf_destroy() -> Dict[str, Any]:
    return run_tf_command(["destroy", "-auto-approve", "-input=false", "-no-color"], timeout=600)


def get_current_tf_state() -> Dict[str, Any]:
    """Reads terraform.tfstate and parses resources."""
    state_file = TERRAFORM_DIR / "terraform.tfstate"
    if not state_file.exists():
        return {"exists": False, "resources": [], "outputs": {}}

    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        resources = []
        for r in data.get("resources", []):
            resources.append({
                "type": r.get("type"),
                "name": r.get("name"),
                "provider": r.get("provider"),
                "instances_count": len(r.get("instances", [])),
                "instances": [
                    {
                        "attributes": inst.get("attributes", {}),
                    }
                    for inst in r.get("instances", [])
                ]
            })
        outputs = data.get("outputs", {})
        return {
            "exists": True,
            "serial": data.get("serial"),
            "lineage": data.get("lineage"),
            "resources": resources,
            "outputs": outputs
        }
    except Exception as e:
        return {"exists": True, "error": str(e), "resources": []}
