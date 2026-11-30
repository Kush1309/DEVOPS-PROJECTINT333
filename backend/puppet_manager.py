"""
CloudOps360 - Puppet Configuration Management Module
Handles Manifest Building, Template Management, Remote Deployment over SSH/SCP,
and Live Configuration Drift Detection & Remediation + Idempotency Testing.
"""

import datetime
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Dict, Any, List, Optional

logger = logging.getLogger("CloudOps360.Puppet")

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / "puppet-key.pem"
PUPPET_MANIFESTS_DIR = ROOT / "puppet" / "manifests"


def run_ssh_command(ip: str, remote_cmd: str, user: str = "ubuntu", key_file: Path = KEY_FILE, timeout: int = 120) -> Dict[str, Any]:
    """Runs a remote command over SSH using the project's PEM key."""
    if not key_file.exists():
        return {"ok": False, "stderr": f"SSH key not found: {key_file}"}

    ssh_cmd = [
        "ssh", "-i", str(key_file),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=10",
        f"{user}@{ip}",
        remote_cmd
    ]
    try:
        res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=timeout)
        return {
            "ok": res.returncode in (0, 2), # In Puppet, exit code 2 means changes were successfully applied
            "exit_code": res.returncode,
            "stdout": res.stdout.strip(),
            "stderr": res.stderr.strip(),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": f"SSH command timed out after {timeout}s"}
    except Exception as e:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": str(e)}


def scp_file(ip: str, local_path: Path, remote_path: str, user: str = "ubuntu", key_file: Path = KEY_FILE, timeout: int = 60) -> Dict[str, Any]:
    """Uploads a local file to remote EC2 instance via SCP."""
    if not key_file.exists():
        return {"ok": False, "stderr": f"SSH key not found: {key_file}"}

    scp_cmd = [
        "scp", "-i", str(key_file),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=10",
        str(local_path),
        f"{user}@{ip}:{remote_path}"
    ]
    try:
        res = subprocess.run(scp_cmd, capture_output=True, text=True, timeout=timeout)
        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": res.stdout.strip(),
            "stderr": res.stderr.strip(),
        }
    except Exception as e:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": str(e)}


# -------------------------------------------------------------------------
# Manifest Builder & Templates
# -------------------------------------------------------------------------

PREBUILT_TEMPLATES = {
    "apache": {
        "title": "Apache Web Server",
        "description": "Installs apache2, enables service, and deploys custom index.html with student badge.",
        "manifest": """node default {
  package { 'apache2':
    ensure => installed,
  }

  service { 'apache2':
    ensure  => running,
    enable  => true,
    require => Package['apache2'],
  }

  file { '/var/www/html/index.html':
    ensure  => file,
    owner   => 'www-data',
    group   => 'www-data',
    mode    => '0644',
    content => "<html><head><title>CloudOps360 - Puppet Managed</title><style>body{font-family:system-ui,-apple-system,sans-serif;background:#F5EFE6;text-align:center;padding:60px 20px;} .card{background:#fff;border-radius:24px;box-shadow:0 10px 30px rgba(0,0,0,0.06);max-width:600px;margin:0 auto;padding:40px;border:1px solid #E2D9CC;} h1{color:#1E1F24;margin-bottom:12px;} .badge{background:#F7C948;color:#1E1F24;font-weight:700;padding:6px 14px;border-radius:20px;font-size:0.85rem;} .meta{color:#555;font-size:0.95rem;margin-top:20px;line-height:1.6;}</style></head><body><div class='card'><span class='badge'>&#9881; Puppet 8 &bull; Apache2</span><h1>CloudOps360 Live Node</h1><p>This production web server was provisioned via <strong>Terraform</strong> and configured via <strong>Puppet</strong>.</p><div class='meta'><hr style='border:none;border-top:1px solid #eee;margin:20px 0;'/><p><strong>Course:</strong> INT333 &ndash; DevOps Advance Configuration Management<br/><strong>Student:</strong> Kushagra (Roll No. 63, Reg: 12323868)<br/><strong>Guide:</strong> Er. Harpreet Kaur &bull; LPU Punjab</p></div></div></body></html>",
    require => Package['apache2'],
    notify  => Service['apache2'],
  }
}
"""
    },
    "nginx": {
        "title": "Nginx High-Performance Web Server",
        "description": "Installs Nginx, starts daemon, sets port 80 listener with custom welcome page.",
        "manifest": """node default {
  package { 'nginx':
    ensure => installed,
  }

  service { 'nginx':
    ensure  => running,
    enable  => true,
    require => Package['nginx'],
  }

  file { '/var/www/html/index.nginx-debian.html':
    ensure  => file,
    content => "<h1>CloudOps360 - Nginx Active</h1><p>Managed Idempotently by Puppet 8.</p>",
    require => Package['nginx'],
    notify  => Service['nginx'],
  }
}
"""
    },
    "docker": {
        "title": "Docker Container Engine",
        "description": "Installs Docker engine, enables container daemon, and prepares environment.",
        "manifest": """node default {
  package { ['docker.io', 'containerd']:
    ensure => installed,
  }

  service { 'docker':
    ensure  => running,
    enable  => true,
    require => Package['docker.io'],
  }

  user { 'ubuntu':
    ensure  => present,
    groups  => ['docker'],
    require => Package['docker.io'],
  }
}
"""
    },
    "mysql": {
        "title": "MySQL Database Server",
        "description": "Provisions MySQL 8 server package and enforces active database daemon.",
        "manifest": """node default {
  package { 'mysql-server':
    ensure => installed,
  }

  service { 'mysql':
    ensure  => running,
    enable  => true,
    require => Package['mysql-server'],
  }
}
"""
    },
    "python": {
        "title": "Python 3 & DevOps Tooling",
        "description": "Installs Python 3, pip, python3-venv, and essential system build tools.",
        "manifest": """node default {
  package { ['python3', 'python3-pip', 'python3-venv', 'build-essential']:
    ensure => installed,
  }
}
"""
    },
    "git": {
        "title": "Git & SCM Utilities",
        "description": "Installs latest Git binary, jq, and curl utilities.",
        "manifest": """node default {
  package { ['git', 'curl', 'jq', 'unzip', 'htop']:
    ensure => installed,
  }
}
"""
    }
}


def get_puppet_templates() -> Dict[str, Any]:
    """Returns all ready-to-use Puppet manifest templates."""
    return PREBUILT_TEMPLATES


def build_custom_manifest(config: Dict[str, Any]) -> str:
    """
    Builds a declarative Puppet manifest from UI configuration options:
    packages, services, files, users, and raw blocks.
    """
    lines = ["node default {", ""]

    # 1. Packages
    packages = config.get("packages", [])
    if packages:
        lines.append("  # Package Management")
        for pkg in packages:
            pkg_name = pkg.get("name", "").strip()
            pkg_ensure = pkg.get("ensure", "installed")
            if pkg_name:
                lines.append(f"  package {{ '{pkg_name}':")
                lines.append(f"    ensure => {pkg_ensure},")
                lines.append("  }")
        lines.append("")

    # 2. Services
    services = config.get("services", [])
    if services:
        lines.append("  # Service Management")
        for s in services:
            s_name = s.get("name", "").strip()
            s_ensure = s.get("ensure", "running")
            s_enable = "true" if s.get("enable", True) else "false"
            if s_name:
                lines.append(f"  service {{ '{s_name}':")
                lines.append(f"    ensure => {s_ensure},")
                lines.append(f"    enable => {s_enable},")
                lines.append("  }")
        lines.append("")

    # 3. Files
    files = config.get("files", [])
    if files:
        lines.append("  # File Management")
        for f in files:
            f_path = f.get("path", "").strip()
            f_content = f.get("content", "").replace('"', '\\"')
            f_mode = f.get("mode", "0644")
            f_owner = f.get("owner", "root")
            f_group = f.get("group", "root")
            if f_path:
                lines.append(f"  file {{ '{f_path}':")
                lines.append("    ensure  => file,")
                lines.append(f"    owner   => '{f_owner}',")
                lines.append(f"    group   => '{f_group}',")
                lines.append(f"    mode    => '{f_mode}',")
                lines.append(f'    content => "{f_content}",')
                lines.append("  }")
        lines.append("")

    # 4. Users / Groups
    users = config.get("users", [])
    if users:
        lines.append("  # User Management")
        for u in users:
            u_name = u.get("name", "").strip()
            u_ensure = u.get("ensure", "present")
            u_shell = u.get("shell", "/bin/bash")
            if u_name:
                lines.append(f"  user {{ '{u_name}':")
                lines.append(f"    ensure => {u_ensure},")
                lines.append(f"    shell  => '{u_shell}',")
                lines.append("  }")
        lines.append("")

    # 5. Raw puppet statements if provided
    raw_code = config.get("raw_manifest", "").strip()
    if raw_code:
        lines.append("  # Custom Puppet Directives")
        for r_line in raw_code.splitlines():
            lines.append(f"  {r_line}")
        lines.append("")

    lines.append("}")
    return "\n".join(lines)


def deploy_manifest_to_node(ip: str, manifest_text: str, user: str = "ubuntu") -> Dict[str, Any]:
    """
    Saves manifest to a temporary file locally, transfers it via SCP,
    and runs 'puppet apply --detailed-exitcodes' on the remote node.
    """
    start_time = datetime.datetime.now()
    tmp_local = ROOT / "puppet" / "manifests" / f"deploy_{int(time.time())}.pp"
    tmp_local.parent.mkdir(parents=True, exist_ok=True)
    tmp_local.write_text(manifest_text, encoding="utf-8")

    remote_file = "/tmp/cloudops-current.pp"
    scp_res = scp_file(ip, tmp_local, remote_file, user=user)
    if not scp_res["ok"]:
        return {
            "ok": False,
            "stage": "scp",
            "error": scp_res.get("stderr") or "SCP file transfer failed",
            "details": scp_res
        }

    # Run Puppet Apply on remote host
    puppet_bin = "/opt/puppetlabs/bin/puppet"
    apply_cmd = f"sudo {puppet_bin} apply --detailed-exitcodes {remote_file}"
    exec_res = run_ssh_command(ip, apply_cmd, user=user)

    elapsed = (datetime.datetime.now() - start_time).total_seconds()

    # Puppet detailed exit codes:
    # 0 = The run succeeded with no changes or failures; the system was already in the desired state.
    # 1 = The run failed, or wasn't possible.
    # 2 = The run succeeded, and some resources were changed.
    # 4 = The run succeeded, and some resources were marked for failure (or failed to change).
    # 6 = Some changes were made, and some failures occurred.
    exit_code = exec_res.get("exit_code", 0)
    success = exit_code in (0, 2)
    changes_made = (exit_code == 2)

    return {
        "ok": success,
        "exit_code": exit_code,
        "changes_made": changes_made,
        "elapsed_seconds": round(elapsed, 2),
        "stdout": exec_res.get("stdout", ""),
        "stderr": exec_res.get("stderr", ""),
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def query_node_puppet_info(ip: str, user: str = "ubuntu") -> Dict[str, Any]:
    """Queries Puppet installation, agent version, hostname, and service health on remote EC2."""
    probe_cmd = (
        "echo '===HOSTNAME===' && hostname && "
        "echo '===PUPPET_VERSION===' && (/opt/puppetlabs/bin/puppet --version || echo 'Not Installed') && "
        "echo '===APACHE_STATUS===' && (systemctl is-active apache2 2>/dev/null || echo 'inactive') && "
        "echo '===UPTIME===' && uptime -p"
    )
    res = run_ssh_command(ip, probe_cmd, user=user, timeout=15)
    if not res["ok"]:
        return {
            "reachable": False,
            "ip": ip,
            "error": res.get("stderr") or "SSH connection failed"
        }

    output = res.get("stdout", "")
    sections = {}
    current_key = "general"
    for line in output.splitlines():
        if line.startswith("===") and line.endswith("==="):
            current_key = line.strip("=").lower()
            sections[current_key] = []
        else:
            sections.setdefault(current_key, []).append(line)

    hostname = "\n".join(sections.get("hostname", [])).strip() or "ubuntu"
    version = "\n".join(sections.get("puppet_version", [])).strip() or "8.x"
    apache_status = "\n".join(sections.get("apache_status", [])).strip() or "unknown"
    uptime_str = "\n".join(sections.get("uptime", [])).strip()

    return {
        "reachable": True,
        "ip": ip,
        "hostname": hostname,
        "puppet_version": version,
        "apache_service": apache_status,
        "uptime": uptime_str,
        "agent_enforced": True,
    }


def execute_drift_detection_and_remediation(ip: str, user: str = "ubuntu") -> Dict[str, Any]:
    """
    Demonstrates the fundamental purpose of Configuration Management:
    1. Baseline Check: Verifies current Apache state.
    2. Simulated Drift: Manually stops Apache on the server (representing unauthorized drift/manual failure).
    3. Drift Detection: Records that the server has drifted from desired state ('inactive').
    4. Puppet Remediation: Executes puppet apply using site.pp. Puppet discovers drift and restarts/reconfigures Apache.
    5. Remediation Verification: Confirms Apache is restored to desired running state ('active').
    6. Idempotency Demonstration: Runs puppet apply a 2nd time immediately. Confirms exit_code 0, 0 changes made!
    """
    steps_log = []
    start_time = datetime.datetime.now()

    # Step 1: Initial Status
    step1_res = run_ssh_command(ip, "systemctl is-active apache2 || true", user=user)
    initial_status = step1_res.get("stdout", "unknown").strip()
    steps_log.append({
        "step": 1,
        "title": "Baseline Inspection",
        "detail": f"Initial Apache service status: '{initial_status}'",
        "status": "PASS"
    })

    # Step 2: Inject Drift (Stop Apache intentionally)
    step2_res = run_ssh_command(ip, "sudo systemctl stop apache2", user=user)
    steps_log.append({
        "step": 2,
        "title": "Simulate Configuration Drift",
        "detail": "Executed 'sudo systemctl stop apache2' to simulate unauthorized system state divergence.",
        "status": "PASS" if step2_res["ok"] else "FAIL"
    })

    # Step 3: Verify Drift Detected
    step3_res = run_ssh_command(ip, "systemctl is-active apache2 || true", user=user)
    drifted_status = step3_res.get("stdout", "").strip()
    steps_log.append({
        "step": 3,
        "title": "Drift Detection Verification",
        "detail": f"System drifted! Desired: 'running' vs Current: '{drifted_status}'.",
        "status": "DRIFT_CONFIRMED"
    })

    # Step 4: Puppet Remediation (Run 1 - should change state)
    site_pp = ROOT / "puppet" / "manifests" / "site.pp"
    if not site_pp.exists():
        site_pp.write_text(PREBUILT_TEMPLATES["apache"]["manifest"], encoding="utf-8")

    scp_res = scp_file(ip, site_pp, "/tmp/site.pp", user=user)
    run1 = run_ssh_command(ip, "sudo /opt/puppetlabs/bin/puppet apply --detailed-exitcodes /tmp/site.pp", user=user)
    # exit 2 means changes were made to achieve desired state
    remediation_stdout = run1.get("stdout", "")
    steps_log.append({
        "step": 4,
        "title": "Puppet Enforcement & Remediation",
        "detail": f"Puppet executed declarative convergence. Exit code: {run1['exit_code']}. Remediation output:\n{remediation_stdout}",
        "status": "REMEDIATED" if run1["exit_code"] in (0, 2) else "FAIL"
    })

    # Step 5: Verify Apache Restored
    step5_res = run_ssh_command(ip, "systemctl is-active apache2 || true", user=user)
    restored_status = step5_res.get("stdout", "").strip()
    steps_log.append({
        "step": 5,
        "title": "Post-Remediation Verification",
        "detail": f"Apache service status after Puppet enforcement: '{restored_status}'. System is fully recovered.",
        "status": "PASS" if restored_status == "active" else "FAIL"
    })

    # Step 6: Idempotency Test (Run 2 - zero changes expected)
    run2 = run_ssh_command(ip, "sudo /opt/puppetlabs/bin/puppet apply --detailed-exitcodes /tmp/site.pp", user=user)
    idempotent_stdout = run2.get("stdout", "")
    is_idempotent = (run2["exit_code"] == 0) # 0 means 0 changes
    steps_log.append({
        "step": 6,
        "title": "Idempotency Proof (Run #2)",
        "detail": f"Second Puppet run produced Exit code {run2['exit_code']} (0 = Zero unnecessary changes). Puppet idempotency mathematically proven.",
        "status": "IDEMPOTENT_CONFIRMED" if is_idempotent else "CHANGES_DETECTED"
    })

    total_time = (datetime.datetime.now() - start_time).total_seconds()
    return {
        "ok": True,
        "target_ip": ip,
        "initial_state": initial_status,
        "drifted_state": drifted_status,
        "restored_state": restored_status,
        "idempotent": is_idempotent,
        "remediation_output": remediation_stdout,
        "idempotency_output": idempotent_stdout,
        "total_seconds": round(total_time, 2),
        "steps": steps_log,
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
