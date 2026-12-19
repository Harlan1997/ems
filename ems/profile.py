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
    """An EDA tool profile."""
    name: str
    version: str = ""
    description: str = ""
    level: str = "user"  # system | team | project | user
    source_path: str = ""
    tools: list[ToolEntry] = field(default_factory=list)
    env_vars: list[EnvVar] = field(default_factory=list)
    license: Optional[LicenseConfig] = None
    dependencies: list[str] = field(default_factory=list)


def parse_profile(filepath: Path, level: str = "user") -> Profile:
    """Parse a YAML profile file into a Profile object."""
    with open(filepath, 'r') as f:
        data = yaml.safe_load(f)

    if not data:
        raise ValueError(f"Empty profile: {filepath}")

    name = data.get('name', filepath.stem)
    profile = Profile(
        name=name,
        version=str(data.get('version', '')),
        description=data.get('description', ''),
        level=level,
        source_path=str(filepath),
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

    # Parse dependencies
    profile.dependencies = data.get('dependencies', [])

    return profile
