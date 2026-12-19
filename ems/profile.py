from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import yaml


@dataclass
class ToolEntry:
    """A single EDA tool entry."""
    name: str
    path: str
    executable: str = ""


@dataclass
class EnvVar:
    """An environment variable setting."""
    name: str
    value: Optional[str] = None  # direct set
    prepend: list[str] = field(default_factory=list)
    append: list[str] = field(default_factory=list)


@dataclass
class LicenseConfig:
    """License server configuration."""
    type: str = "flexlm"  # flexlm | cdslmd | synopsyslmd
    server: str = ""
    port: int = 27000
    vendor_daemon_port: Optional[int] = None
    feature: Optional[str] = None
    env_var: str = "LM_LICENSE_FILE"
    value: str = ""


@dataclass
class Profile:
    """An EDA tool or CAD flow profile."""
    name: str
    version: str = ""
    description: str = ""
    level: str = "user"  # system | team | project | use | user
    source_path: str = ""
    tools: list[ToolEntry] = field(default_factory=list)
    env_vars: list[EnvVar] = field(default_factory=list)
    license: Optional[LicenseConfig] = None
    dependencies: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    default: bool = False
    bundle: bool = False
    versioned_id: bool = False

    @property
    def id(self) -> str:
        """Canonical profile identifier used in EMS_LOADED_PROFILES."""
        if self.versioned_id and self.version:
            return f"{self.name}/{self.version}"
        return self.name

    @property
    def display_name(self) -> str:
        """Tool/version display string."""
        if self.version and (self.versioned_id or "/" not in self.name):
            return f"{self.name}/{self.version}" if self.versioned_id else self.name
        return self.name


def parse_profile(
    filepath: Path,
    level: str = "user",
    tool_namespace: Optional[str] = None,
) -> Profile:
    """Parse a YAML profile file into a Profile object.

    Supports both flat files (<dir>/<name>.yaml) and tree layout
    (<dir>/<tool>/<version>.yaml where tool_namespace=<tool>).
    """
    with open(filepath, 'r') as f:
        data = yaml.safe_load(f)

    if not data or not isinstance(data, dict):
        raise ValueError(f"Empty or invalid profile: {filepath}")

    versioned_id = tool_namespace is not None
    raw_name = str(data.get('name', tool_namespace or filepath.stem))
    raw_version = str(data.get('version', filepath.stem if tool_namespace else ''))

    if "/" in raw_name:
        split_name, split_ver = raw_name.split("/", 1)
        raw_name = split_name
        if not data.get('version'):
            raw_version = split_ver
        versioned_id = True

    profile = Profile(
        name=raw_name,
        version=raw_version,
        description=data.get('description', ''),
        level=level,
        source_path=str(filepath),
        default=bool(data.get('default', False)),
        bundle=bool(data.get('bundle', False)),
        versioned_id=versioned_id,
    )

    # Parse tools
    tools_data = data.get('tools', {})
    for tool_name, tool_info in tools_data.items():
        if isinstance(tool_info, dict):
            profile.tools.append(ToolEntry(
                name=tool_name,
                path=tool_info.get('path', ''),
                executable=tool_info.get('executable', tool_name),
            ))
        elif isinstance(tool_info, str):
            profile.tools.append(ToolEntry(name=tool_name, path=tool_info))

    # Parse environment variables
    env_data = data.get('environment', {})
    for var_name, var_value in env_data.items():
        if isinstance(var_value, dict):
            profile.env_vars.append(EnvVar(
                name=var_name,
                value=var_value.get('value'),
                prepend=var_value.get('prepend', []),
                append=var_value.get('append', []),
            ))
        elif isinstance(var_value, str):
            profile.env_vars.append(EnvVar(name=var_name, value=var_value))
        elif isinstance(var_value, list):
            profile.env_vars.append(EnvVar(name=var_name, prepend=var_value))

    # Parse license
    lic_data = data.get('license', None)
    if lic_data and isinstance(lic_data, dict):
        profile.license = LicenseConfig(
            type=lic_data.get('type', 'flexlm'),
            server=lic_data.get('server', ''),
            port=int(lic_data.get('port', 27000)),
            vendor_daemon_port=lic_data.get('vendor_daemon_port'),
            feature=lic_data.get('feature'),
            env_var=lic_data.get('env_var', 'LM_LICENSE_FILE'),
            value=lic_data.get('value', ''),
        )

    # Parse dependencies and conflicts
    profile.dependencies = [str(d) for d in (data.get('dependencies', []) or [])]
    profile.conflicts = [str(c) for c in (data.get('conflicts', []) or [])]

    return profile
