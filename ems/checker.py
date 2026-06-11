from __future__ import annotations
"""Health checker — validate tool paths and license connectivity."""
import socket
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .profile import Profile, ToolEntry, LicenseConfig


@dataclass
class CheckResult:
    """Result of a single health check."""
    category: str  # "tool_path" | "executable" | "license" | "env_var"
    target: str
    passed: bool
    message: str
    severity: str = "error"  # "error" | "warning" | "info"


@dataclass
class ProfileCheckReport:
    """Health check report for a profile."""
    profile_name: str
    results: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results if r.severity == "error")

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.passed)


def check_profile(profile: Profile, timeout: float = 3.0) -> ProfileCheckReport:
    """Run all health checks on a profile."""
    report = ProfileCheckReport(profile_name=profile.name)

    # Check tool paths
    for tool in profile.tools:
        report.results.extend(check_tool(tool))

    # Check license
    if profile.license:
        report.results.extend(check_license(profile.license, timeout))

    # Check env var paths
    for env_var in profile.env_vars:
        paths = env_var.prepend + env_var.append
        for p in paths:
            # Only check entries that look like filesystem paths
            if p.startswith("/"):
                exists = Path(p).exists()
                report.results.append(CheckResult(
                    category="env_path",
                    target=f"{env_var.name}: {p}",
                    passed=exists,
                    message="Path exists" if exists else f"Path not found: {p}",
                    severity="warning",
                ))

    return report


def check_tool(tool: ToolEntry) -> list[CheckResult]:
    """Check if tool path and executable exist."""
    results: list[CheckResult] = []

    # Check tool directory
    tool_path = Path(tool.path)
    path_exists = tool_path.is_dir()
    results.append(CheckResult(
        category="tool_path",
        target=f"{tool.name}: {tool.path}",
        passed=path_exists,
        message="Directory exists" if path_exists else f"Directory not found: {tool.path}",
    ))

    # Check executable
    if tool.executable and path_exists:
        exe_path = tool_path / tool.executable
        exe_exists = exe_path.is_file() or _which(tool.executable, str(tool_path)) is not None
        results.append(CheckResult(
            category="executable",
            target=f"{tool.name}: {tool.executable}",
            passed=exe_exists,
            message="Executable found" if exe_exists else f"Executable not found: {tool.executable}",
        ))

    return results


def check_license(lic: LicenseConfig, timeout: float = 3.0) -> list[CheckResult]:
    """Check license server connectivity."""
    results: list[CheckResult] = []

    if not lic.server:
        results.append(CheckResult(
            category="license",
            target="license_server",
            passed=False,
            message="No license server configured",
            severity="warning",
        ))
        return results

    # Check main port
    reachable = _check_port(lic.server, lic.port, timeout)
    results.append(CheckResult(
        category="license",
        target=f"{lic.server}:{lic.port}",
        passed=reachable,
        message="License server reachable" if reachable
                else f"Cannot connect to {lic.server}:{lic.port} (timeout={timeout}s)",
    ))

    # Check vendor daemon port if specified
    if lic.vendor_daemon_port:
        vd_reachable = _check_port(lic.server, lic.vendor_daemon_port, timeout)
        results.append(CheckResult(
            category="license",
            target=f"{lic.server}:{lic.vendor_daemon_port} (vendor)",
            passed=vd_reachable,
            message="Vendor daemon reachable" if vd_reachable
                    else f"Cannot connect to vendor daemon {lic.server}:{lic.vendor_daemon_port}",
        ))

    return results


def _check_port(host: str, port: int, timeout: float = 3.0) -> bool:
    """Check if a TCP port is reachable."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        return False


def _which(executable: str, extra_path: Optional[str] = None) -> Optional[str]:
    """Simple which implementation."""
    search_paths = []
    if extra_path:
        search_paths.append(extra_path)
    search_paths.extend(os.environ.get("PATH", "").split(":"))

    for d in search_paths:
        candidate = Path(d) / executable
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            return str(candidate)
    return None
