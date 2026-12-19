from __future__ import annotations
"""Environment variable manipulation and shell script generation."""
import os
import sys
from typing import Optional

from .profile import Profile, EnvVar
from .shell import normalize_shell


def generate_load_script(profiles: list[Profile], shell: str = "bash") -> str:
    """Generate shell script to load profiles into the environment.

    Args:
        profiles: List of profiles to load (in dependency order).
        shell: Target shell (bash, zsh, fish, tcsh, csh).

    Returns:
        Shell script string to be eval'd.
    """
    norm_shell = normalize_shell(shell)
    lines: list[str] = []
    if norm_shell != "tcsh":
        lines.append(f"# EMS: Loading {len(profiles)} profile(s)")

    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    loaded_list = [p for p in loaded.split(":") if p]

    for profile in profiles:
        if norm_shell != "tcsh":
            lines.append(f"# Profile: {profile.id} ({profile.level})")

        # Set environment variables
        for env_var in profile.env_vars:
            lines.extend(_gen_env_var(env_var, norm_shell))

        # Set license env var
        if profile.license and profile.license.env_var and profile.license.value:
            lines.append(_gen_export(
                profile.license.env_var,
                profile.license.value,
                norm_shell,
            ))

        # Track loaded profile
        if profile.id not in loaded_list:
            loaded_list.append(profile.id)

    # Update loaded profiles tracker
    new_loaded = ":".join(loaded_list)
    lines.append(_gen_export("EMS_LOADED_PROFILES", new_loaded, norm_shell))
    if norm_shell == "tcsh":
        lines.append("rehash;")
    lines.append("")

    return "\n".join(lines)


def generate_unload_script(
    profiles: list[Profile],
    shell: str = "bash",
    remaining_profiles: Optional[list[Profile]] = None,
) -> str:
    """Generate shell script to unload profiles from the environment."""
    norm_shell = normalize_shell(shell)
    lines: list[str] = []
    if norm_shell != "tcsh":
        lines.append(f"# EMS: Unloading {len(profiles)} profile(s)")

    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    loaded_list = [p for p in loaded.split(":") if p]

    fallback_values, protected_paths = _collect_remaining_env(remaining_profiles or [])

    for profile in profiles:
        if norm_shell != "tcsh":
            lines.append(f"# Unloading: {profile.id}")

        for env_var in profile.env_vars:
            lines.extend(_gen_unset_env_var(
                env_var,
                norm_shell,
                fallback_values=fallback_values,
                protected_paths=protected_paths.get(env_var.name, set()),
            ))

        # Unset or restore license env var
        if profile.license and profile.license.env_var:
            lic_var = profile.license.env_var
            if lic_var in fallback_values:
                lines.append(_gen_export(lic_var, fallback_values[lic_var], norm_shell))
            else:
                lines.append(_gen_unset(lic_var, norm_shell))

        if profile.id in loaded_list:
            loaded_list.remove(profile.id)
        elif profile.name in loaded_list:
            loaded_list.remove(profile.name)

    new_loaded = ":".join(loaded_list)
    if new_loaded:
        lines.append(_gen_export("EMS_LOADED_PROFILES", new_loaded, norm_shell))
    else:
        lines.append(_gen_unset("EMS_LOADED_PROFILES", norm_shell))
    if norm_shell == "tcsh":
        lines.append("rehash;")
    lines.append("")

    return "\n".join(lines)


def generate_switch_script(
    to_unload: list[Profile],
    to_load: list[Profile],
    shell: str = "bash",
    remaining_profiles: Optional[list[Profile]] = None,
) -> str:
    """Generate an atomic shell script to unload old profile(s) and load new profile(s)."""
    norm_shell = normalize_shell(shell)
    lines: list[str] = []
    if norm_shell != "tcsh":
        lines.append(
            f"# EMS: Switching {[p.id for p in to_unload]} -> {[p.id for p in to_load]}"
        )

    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    loaded_list = [p for p in loaded.split(":") if p]

    # Include both staying profiles and incoming profiles when protecting shared vars/paths
    fallback_values, protected_paths = _collect_remaining_env(
        [*(remaining_profiles or []), *to_load]
    )

    replace_anchor: Optional[int] = None
    for profile in to_unload:
        if norm_shell != "tcsh":
            lines.append(f"# Unloading: {profile.id}")
        for env_var in profile.env_vars:
            lines.extend(_gen_unset_env_var(
                env_var,
                norm_shell,
                fallback_values=fallback_values,
                protected_paths=protected_paths.get(env_var.name, set()),
            ))
        if profile.license and profile.license.env_var:
            lic_var = profile.license.env_var
            if lic_var in fallback_values:
                lines.append(_gen_export(lic_var, fallback_values[lic_var], norm_shell))
            else:
                lines.append(_gen_unset(lic_var, norm_shell))

        for candidate_id in (profile.id, profile.name):
            if candidate_id in loaded_list:
                idx = loaded_list.index(candidate_id)
                if replace_anchor is None:
                    replace_anchor = idx
                loaded_list.remove(candidate_id)
                break

    insert_at = replace_anchor if replace_anchor is not None else len(loaded_list)
    for profile in to_load:
        if norm_shell != "tcsh":
            lines.append(f"# Loading: {profile.id} ({profile.level})")
        for env_var in profile.env_vars:
            lines.extend(_gen_env_var(env_var, norm_shell))
        if profile.license and profile.license.env_var and profile.license.value:
            lines.append(_gen_export(
                profile.license.env_var,
                profile.license.value,
                norm_shell,
            ))
        if profile.id not in loaded_list:
            loaded_list.insert(insert_at, profile.id)
            insert_at += 1

    new_loaded = ":".join(loaded_list)
    if new_loaded:
        lines.append(_gen_export("EMS_LOADED_PROFILES", new_loaded, norm_shell))
    else:
        lines.append(_gen_unset("EMS_LOADED_PROFILES", norm_shell))
    if norm_shell == "tcsh":
        lines.append("rehash;")
    lines.append("")

    return "\n".join(lines)


def generate_use_script(
    directory: str,
    shell: str = "bash",
    append: bool = False,
) -> str:
    """Generate shell script to add a directory to EMS_PATH (like 'module use')."""
    norm_shell = normalize_shell(shell)
    current = [p for p in os.environ.get("EMS_PATH", "").split(":") if p]
    if directory in current:
        if not append:
            current.remove(directory)
            current.insert(0, directory)
    else:
        if append:
            current.append(directory)
        else:
            current.insert(0, directory)

    lines: list[str] = []
    if norm_shell != "tcsh":
        lines.append(f"# EMS: Using profile path {directory}")
    lines.append(_gen_export("EMS_PATH", ":".join(current), norm_shell))
    lines.append("")
    return "\n".join(lines)


def generate_unuse_script(directory: str, shell: str = "bash") -> str:
    """Generate shell script to remove a directory from EMS_PATH (like 'module unuse')."""
    norm_shell = normalize_shell(shell)
    current = [p for p in os.environ.get("EMS_PATH", "").split(":") if p and p != directory]

    lines: list[str] = []
    if norm_shell != "tcsh":
        lines.append(f"# EMS: Unusing profile path {directory}")
    if current:
        lines.append(_gen_export("EMS_PATH", ":".join(current), norm_shell))
    else:
        lines.append(_gen_unset("EMS_PATH", norm_shell))
    lines.append("")
    return "\n".join(lines)


def _collect_remaining_env(
    remaining_profiles: list[Profile],
) -> tuple[dict[str, str], dict[str, set[str]]]:
    """Collect direct env values and PATH-like entries still needed by loaded profiles."""
    fallback_values: dict[str, str] = {}
    protected_paths: dict[str, set[str]] = {}

    for prof in remaining_profiles:
        for env_var in prof.env_vars:
            if env_var.value is not None:
                fallback_values[env_var.name] = env_var.value
            else:
                bucket = protected_paths.setdefault(env_var.name, set())
                bucket.update(p for p in (env_var.prepend + env_var.append) if p)
        if prof.license and prof.license.env_var and prof.license.value:
            fallback_values[prof.license.env_var] = prof.license.value

    return fallback_values, protected_paths


def _escape_posix_double(value: str) -> str:
    """Escape characters that are special inside POSIX double quotes."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
    )


def _escape_fish_double(value: str) -> str:
    """Escape characters that are special inside fish double quotes."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
    )


def _quote_tcsh(value: str) -> str:
    """Quote a literal value for tcsh/csh using single quotes."""
    escaped = value.replace("'", r"'\''").replace("!", r"\!")
    return f"'{escaped}'"


def _gen_env_var(env_var: EnvVar, shell: str) -> list[str]:
    """Generate shell commands for a single env var."""
    lines: list[str] = []

    if env_var.value is not None:
        lines.append(_gen_export(env_var.name, env_var.value, shell))
        return lines

    prepends = [p for p in env_var.prepend if p]
    appends = [p for p in env_var.append if p]
    if not prepends and not appends:
        return lines

    name = env_var.name

    if shell == "tcsh":
        lines.append(f"if ( ! $?{name} ) setenv {name} '';")
        if prepends and appends:
            pre_prefix = _quote_tcsh(":".join(prepends) + ":")
            app_suffix = _quote_tcsh(":" + ":".join(appends))
            only_both = _quote_tcsh(":".join(prepends + appends))
            lines.append(f'if ( "${name}" != "" ) setenv {name} {pre_prefix}"${name}"{app_suffix};')
            lines.append(f'if ( "${name}" == "" ) setenv {name} {only_both};')
        elif prepends:
            pre_prefix = _quote_tcsh(":".join(prepends) + ":")
            only_pre = _quote_tcsh(":".join(prepends))
            lines.append(f'if ( "${name}" != "" ) setenv {name} {pre_prefix}"${name}";')
            lines.append(f'if ( "${name}" == "" ) setenv {name} {only_pre};')
        else:
            app_suffix = _quote_tcsh(":" + ":".join(appends))
            only_app = _quote_tcsh(":".join(appends))
            lines.append(f'if ( "${name}" != "" ) setenv {name} "${name}"{app_suffix};')
            lines.append(f'if ( "${name}" == "" ) setenv {name} {only_app};')
    elif shell == "fish":
        pre_items = [f'"{_escape_fish_double(p)}"' for p in prepends]
        app_items = [f'"{_escape_fish_double(p)}"' for p in appends]
        if name == "PATH":
            items = pre_items + ["$PATH"] + app_items
            lines.append(f"set -gx PATH {' '.join(items)}")
        else:
            items = pre_items + [f"(string split : -- ${name})"] + app_items
            lines.append(f"set -gx {name} (string join : -- {' '.join(items)})")
    else:
        pre_str = ":".join(_escape_posix_double(p) for p in prepends)
        app_str = ":".join(_escape_posix_double(p) for p in appends)
        if prepends and appends:
            expr = f"{pre_str}${{{name}:+:${name}}}:{app_str}"
        elif prepends:
            expr = f"{pre_str}${{{name}:+:${name}}}"
        else:
            expr = f"${{{name}:+${name}:}}{app_str}"
        lines.append(f'export {name}="{expr}"')

    return lines


def _gen_unset_env_var(
    env_var: EnvVar,
    shell: str,
    fallback_values: Optional[dict[str, str]] = None,
    protected_paths: Optional[set[str]] = None,
) -> list[str]:
    """Generate shell commands to reverse a single env var."""
    lines: list[str] = []
    fallbacks = fallback_values or {}
    protected = protected_paths or set()

    if env_var.value is not None:
        if env_var.name in fallbacks:
            lines.append(_gen_export(env_var.name, fallbacks[env_var.name], shell))
        else:
            lines.append(_gen_unset(env_var.name, shell))
        return lines

    # For PATH-like vars, remove exact colon-delimited entries not needed by other profiles
    all_paths = [
        p for p in (env_var.prepend + env_var.append)
        if p and p not in protected
    ]
    if not all_paths:
        return lines

    name = env_var.name

    if shell == "fish":
        if name == "PATH":
            for path in all_paths:
                qp = f'"{_escape_fish_double(path)}"'
                lines.append(
                    f"while contains -- {qp} $PATH; "
                    f"set -e PATH[(contains -i -- {qp} $PATH)]; end"
                )
        else:
            lines.append(f"set -l _ems_parts (string split : -- ${name})")
            for path in all_paths:
                qp = f'"{_escape_fish_double(path)}"'
                lines.append(
                    f"while contains -- {qp} $_ems_parts; "
                    f"set -e _ems_parts[(contains -i -- {qp} $_ems_parts)]; end"
                )
            lines.append(
                f'if test (count $_ems_parts) -gt 0; '
                f'set -gx {name} (string join : -- $_ems_parts); '
                f'else; set -e {name}; end'
            )
    elif shell == "tcsh":
        py_exe = _quote_tcsh(sys.executable or "python3")
        var_arg = _quote_tcsh(name)
        path_args = " ".join(_quote_tcsh(p) for p in all_paths)
        py_code = (
            "import os,sys; rm=set(sys.argv[2:]); s=chr(58); "
            "print(s.join(p for p in os.environ.get(sys.argv[1],str()).split(s) "
            "if p and p not in rm))"
        )
        lines.append(f'setenv {name} "`{py_exe} -c \'{py_code}\' {var_arg} {path_args}`";')
        lines.append(f'if ( "${name}" == "" ) unsetenv {name};')
    else:
        lines.append(f'_ems_v=":${{{name}:-}}:"')
        for path in all_paths:
            ep = _escape_posix_double(path)
            lines.append(
                f'while [ "${{_ems_v#*:"{ep}":}}" != "$_ems_v" ]; do '
                f'_ems_v="${{_ems_v%%:"{ep}":*}}:${{_ems_v#*:"{ep}":}}"; '
                f'done'
            )
        lines.append('_ems_v="${_ems_v#:}"')
        lines.append('_ems_v="${_ems_v%:}"')
        lines.append(f'if [ -n "$_ems_v" ]; then export {name}="$_ems_v"; else unset {name}; fi')
        lines.append("unset _ems_v")

    return lines


def _gen_export(name: str, value: str, shell: str) -> str:
    """Generate an export statement."""
    if shell == "fish":
        return f'set -gx {name} "{_escape_fish_double(value)}"'
    if shell == "tcsh":
        return f"setenv {name} {_quote_tcsh(value)};"
    return f'export {name}="{_escape_posix_double(value)}"'


def _gen_unset(name: str, shell: str) -> str:
    """Generate an unset statement."""
    if shell == "fish":
        return f"set -e {name}"
    if shell == "tcsh":
        return f"unsetenv {name};"
    return f"unset {name}"
