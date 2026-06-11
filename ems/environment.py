from __future__ import annotations
"""Environment variable manipulation and shell script generation."""
import os
from typing import Optional

from .profile import Profile, EnvVar


def generate_load_script(profiles: list[Profile], shell: str = "bash") -> str:
    """Generate shell script to load profiles into the environment.
    
    Args:
        profiles: List of profiles to load (in dependency order).
        shell: Target shell (bash, zsh, fish).
    
    Returns:
        Shell script string to be eval'd.
    """
    lines: list[str] = []
    lines.append(f"# EMS: Loading {len(profiles)} profile(s)")

    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    loaded_list = [p for p in loaded.split(":") if p]

    for profile in profiles:
        lines.append(f"# Profile: {profile.name} ({profile.level})")

        # Set environment variables
        for env_var in profile.env_vars:
            lines.extend(_gen_env_var(env_var, shell))

        # Set license env var
        if profile.license and profile.license.env_var and profile.license.value:
            lines.append(_gen_export(
                profile.license.env_var,
                profile.license.value,
                shell
            ))

        # Track loaded profile
        if profile.name not in loaded_list:
            loaded_list.append(profile.name)

    # Update loaded profiles tracker
    new_loaded = ":".join(loaded_list)
    lines.append(_gen_export("EMS_LOADED_PROFILES", new_loaded, shell))
    lines.append("")

    return "\n".join(lines)


def generate_unload_script(profiles: list[Profile], shell: str = "bash") -> str:
    """Generate shell script to unload profiles from the environment."""
    lines: list[str] = []
    lines.append(f"# EMS: Unloading {len(profiles)} profile(s)")

    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    loaded_list = [p for p in loaded.split(":") if p]

    for profile in profiles:
        lines.append(f"# Unloading: {profile.name}")

        for env_var in profile.env_vars:
            lines.extend(_gen_unset_env_var(env_var, shell))

        # Unset license
        if profile.license and profile.license.env_var:
            lines.append(_gen_unset(profile.license.env_var, shell))

        if profile.name in loaded_list:
            loaded_list.remove(profile.name)

    new_loaded = ":".join(loaded_list)
    if new_loaded:
        lines.append(_gen_export("EMS_LOADED_PROFILES", new_loaded, shell))
    else:
        lines.append(_gen_unset("EMS_LOADED_PROFILES", shell))
    lines.append("")

    return "\n".join(lines)


def _gen_env_var(env_var: EnvVar, shell: str) -> list[str]:
    """Generate shell commands for a single env var."""
    lines: list[str] = []

    if env_var.value is not None:
        lines.append(_gen_export(env_var.name, env_var.value, shell))
    else:
        current = f"${{{env_var.name}:-}}"
        parts: list[str] = []
        if env_var.prepend:
            parts.extend(env_var.prepend)
        parts.append(current)
        if env_var.append:
            parts.extend(env_var.append)
        combined = ":".join(parts)
        lines.append(_gen_export(env_var.name, combined, shell))

    return lines


def _gen_unset_env_var(env_var: EnvVar, shell: str) -> list[str]:
    """Generate shell commands to reverse a single env var."""
    lines: list[str] = []

    if env_var.value is not None:
        lines.append(_gen_unset(env_var.name, shell))
    else:
        # For PATH-like vars, remove the prepended/appended entries
        all_paths = env_var.prepend + env_var.append
        for path in all_paths:
            if shell == "fish":
                lines.append(f'set -e {env_var.name}[(contains -i -- "{path}" ${env_var.name})]')
            else:
                lines.append(
                    f'export {env_var.name}=$(echo "${env_var.name}" | '
                    f'sed -e "s|{path}:||g" -e "s|:{path}||g" -e "s|{path}||g")'
                )

    return lines


def _gen_export(name: str, value: str, shell: str) -> str:
    """Generate an export statement."""
    if shell == "fish":
        return f'set -gx {name} "{value}"'
    return f'export {name}="{value}"'


def _gen_unset(name: str, shell: str) -> str:
    """Generate an unset statement."""
    if shell == "fish":
        return f'set -e {name}'
    return f'unset {name}'
