from __future__ import annotations
"""Profile Manager — discovery, version resolution, conflict checking, and merging."""
from pathlib import Path
from typing import Optional
import os
import re
import sys

from .config import load_config
from .profile import Profile, parse_profile

# Default search paths
SYSTEM_PROFILE_DIR = Path("/etc/ems/profiles")
TEAM_PROFILE_DIR = Path("/etc/ems/team/profiles")
USER_PROFILE_DIR = Path.home() / ".ems" / "profiles"

PROFILE_LEVELS = ("system", "team", "project", "user", "use")


def _version_sort_key(version: str) -> list[tuple[int, int | str]]:
    """Natural sort key for EDA tool version strings (e.g. '2023.09', 'X-2025.06-SP1')."""
    if not version:
        return [(0, 0)]
    key: list[tuple[int, int | str]] = []
    for part in re.split(r"(\d+)", version):
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part.lower()))
    return key


def get_user_profile_dir() -> Path:
    """Resolve the user-level profile directory."""
    env_dir = os.environ.get("EMS_USER_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return USER_PROFILE_DIR


def get_system_profile_dir() -> Path:
    """Resolve the system-level profile directory."""
    env_dir = os.environ.get("EMS_SYSTEM_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    cfg_dir = str(load_config().get("system_profile_dir", "") or "").strip()
    if cfg_dir:
        return Path(cfg_dir).expanduser()
    return SYSTEM_PROFILE_DIR


def get_team_profile_dirs() -> list[Path]:
    """Resolve one or more team-level profile directories.

    Precedence:
    1. EMS_TEAM_DIR environment variable (supports ':'-separated paths)
    2. team_profile_dir in EMS config (supports ':'-separated paths)
    3. Default /etc/ems/team/profiles
    """
    raw = os.environ.get("EMS_TEAM_DIR", "").strip()
    if not raw:
        raw = str(load_config().get("team_profile_dir", "") or "").strip()
    if raw:
        dirs = [Path(p.strip()).expanduser() for p in raw.split(":") if p.strip()]
        if dirs:
            return dirs
    return [TEAM_PROFILE_DIR]


def get_use_profile_dirs() -> list[Path]:
    """Return dynamic profile directories from EMS_PATH (highest priority first)."""
    raw = os.environ.get("EMS_PATH", "").strip()
    if not raw:
        return []
    return [Path(p.strip()).expanduser() for p in raw.split(":") if p.strip()]


def has_configured_team_dir() -> bool:
    """Return True if a team profile directory is explicitly configured or default exists."""
    if os.environ.get("EMS_TEAM_DIR", "").strip():
        return True
    if str(load_config().get("team_profile_dir", "") or "").strip():
        return True
    return TEAM_PROFILE_DIR.is_dir()


def _find_project_root() -> Optional[Path]:
    """Walk up from cwd to find a project directory containing .ems/.

    Excludes $HOME/.ems and the active user profile directory so the user's
    personal ~/.ems is never mistaken for a project root.
    """
    current = Path.cwd().resolve()
    home_dir = Path.home().resolve()
    user_dir = get_user_profile_dir().resolve()

    for parent in [current, *current.parents]:
        ems_candidate = parent / ".ems"
        if not ems_candidate.is_dir():
            continue
        if parent == home_dir:
            continue
        if (ems_candidate / "profiles").resolve() == user_dir:
            continue
        return parent
    return None


def get_profile_dirs() -> list[tuple[str, Path]]:
    """Return ordered list of (level, path) from lowest to highest priority.

    Order: system → team → project → user → use (EMS_PATH, first entry highest).
    """
    dirs: list[tuple[str, Path]] = []

    # 1. System level (lowest priority)
    dirs.append(("system", get_system_profile_dir()))

    # 2. Team level
    for team_dir in get_team_profile_dirs():
        dirs.append(("team", team_dir))

    # 3. Project level
    project_root = _find_project_root()
    if project_root:
        dirs.append(("project", project_root / ".ems" / "profiles"))

    # 4. User level
    dirs.append(("user", get_user_profile_dir()))

    # 5. Dynamic session paths via `ems use` (EMS_PATH: earlier entry = higher priority)
    for use_dir in reversed(get_use_profile_dirs()):
        dirs.append(("use", use_dir))

    return dirs


def _read_default_marker(tool_dir: Path) -> Optional[str]:
    """Read default version from <tool>/.default or <tool>/.version if present."""
    for marker_name in (".default", ".version"):
        marker = tool_dir / marker_name
        if not marker.is_file():
            continue
        try:
            for raw_line in marker.read_text().splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                m = re.match(r'^set\s+ModulesVersion\s+"?([^"\s]+)"?', line)
                ver = m.group(1) if m else line
                for ext in (".yaml", ".yml"):
                    if ver.endswith(ext):
                        ver = ver[: -len(ext)]
                if ver:
                    return ver
        except OSError:
            continue
    return None


def discover_profiles() -> dict[str, Profile]:
    """Discover all profiles across all levels (both flat and <tool>/<version> trees).

    Returns a dict of profile.id → Profile, with higher-priority levels
    overriding lower-priority ones, and default versions resolved per tool.
    """
    profiles: dict[str, Profile] = {}
    explicit_defaults: dict[str, str] = {}

    for level, profile_dir in get_profile_dirs():
        if not profile_dir.is_dir():
            continue

        # 1. Flat profile files: <profile_dir>/*.yaml|*.yml
        for pattern in ("*.yaml", "*.yml"):
            for yaml_file in sorted(profile_dir.glob(pattern)):
                try:
                    profile = parse_profile(yaml_file, level=level)
                    profiles[profile.id] = profile
                    if profile.default and profile.version:
                        explicit_defaults[profile.name] = profile.version
                except Exception as exc:
                    print(
                        f"Warning: skipping malformed profile {yaml_file}: {exc}",
                        file=sys.stderr,
                    )

        # 2. Tree profile subdirectories: <profile_dir>/<tool>/<version>.yaml|*.yml
        for subdir in sorted(profile_dir.iterdir()):
            if not subdir.is_dir() or subdir.name.startswith("."):
                continue
            tool_name = subdir.name
            marker_ver = _read_default_marker(subdir)
            if marker_ver:
                explicit_defaults[tool_name] = marker_ver

            for pattern in ("*.yaml", "*.yml"):
                for yaml_file in sorted(subdir.glob(pattern)):
                    try:
                        profile = parse_profile(
                            yaml_file,
                            level=level,
                            tool_namespace=tool_name,
                        )
                        profiles[profile.id] = profile
                        if profile.default and profile.version:
                            explicit_defaults[profile.name] = profile.version
                    except Exception as exc:
                        print(
                            f"Warning: skipping malformed profile {yaml_file}: {exc}",
                            file=sys.stderr,
                        )

    # Resolve one default version per tool group (skipping bundle namespaces like 'flow')
    by_tool: dict[str, list[Profile]] = {}
    for prof in profiles.values():
        by_tool.setdefault(prof.name, []).append(prof)

    for tool_name, group in by_tool.items():
        if all(p.bundle for p in group):
            # Bundles (e.g. flow/dv, flow/signoff) only mark default if explicitly set
            target_ver = explicit_defaults.get(tool_name)
            for p in group:
                p.default = bool(target_ver and p.version == target_ver)
            continue

        for p in group:
            p.default = False

        chosen: Optional[Profile] = None
        target_ver = explicit_defaults.get(tool_name)
        if target_ver:
            for p in group:
                if p.version == target_ver:
                    chosen = p
                    break
        if chosen is None:
            chosen = sorted(group, key=lambda p: _version_sort_key(p.version))[-1]
        chosen.default = True

    return profiles


def resolve_profile(
    spec: str,
    all_profiles: Optional[dict[str, Profile]] = None,
) -> Optional[Profile]:
    """Resolve a profile spec ('vcs', 'vcs/X-2025.06', 'flow/dv') to a Profile."""
    catalog = all_profiles if all_profiles is not None else discover_profiles()

    # 1. Exact ID match
    if spec in catalog:
        return catalog[spec]

    # 2. Explicit <tool>/<version> match (also matches flat profile with matching version)
    if "/" in spec:
        tool_name, ver = spec.split("/", 1)
        for p in catalog.values():
            if p.name == tool_name and p.version == ver:
                return p
        return None

    # 3. Bare <tool> name -> pick default version (or latest version)
    candidates = [p for p in catalog.values() if p.name == spec]
    if not candidates:
        return None
    for p in candidates:
        if p.default:
            return p
    return sorted(candidates, key=lambda p: _version_sort_key(p.version))[-1]


def find_profile(name: str) -> Optional[Profile]:
    """Find a specific profile by spec or bare tool name, respecting priority and defaults."""
    return resolve_profile(name)


def resolve_dependencies(
    profile: Profile,
    all_profiles: dict[str, Profile],
    loaded_ids: Optional[list[str]] = None,
) -> list[Profile]:
    """Resolve profile dependencies in topological order.

    Returns list of profiles to load, dependencies first.
    Raises ValueError on missing, circular, or version-conflicting dependencies.
    """
    resolved: list[Profile] = []
    seen_ids: set[str] = set()
    seen_tool_versions: dict[str, str] = {}
    visiting: set[str] = set()
    active_loaded = loaded_ids or []

    def _resolve_dep_spec(dep_spec: str, parent_id: str) -> Profile:
        # If bare tool name is requested and a version of that tool is already loaded, reuse it
        if "/" not in dep_spec and active_loaded:
            for lid in active_loaded:
                lp = all_profiles.get(lid)
                if lp and lp.name == dep_spec and not lp.bundle:
                    return lp
        dep = resolve_profile(dep_spec, all_profiles)
        if dep is None:
            raise ValueError(f"Dependency '{dep_spec}' not found (required by '{parent_id}')")
        return dep

    def _visit(p: Profile) -> None:
        if p.id in seen_ids:
            return
        if p.id in visiting:
            raise ValueError(f"Circular dependency detected: {p.id}")
        if not p.bundle and p.name in seen_tool_versions and seen_tool_versions[p.name] != p.id:
            raise ValueError(
                f"Conflicting versions for '{p.name}' in dependencies: "
                f"'{seen_tool_versions[p.name]}' vs '{p.id}'"
            )

        visiting.add(p.id)
        for dep_spec in p.dependencies:
            dep = _resolve_dep_spec(dep_spec, p.id)
            _visit(dep)
        visiting.discard(p.id)

        seen_ids.add(p.id)
        if not p.bundle:
            seen_tool_versions[p.name] = p.id
        resolved.append(p)

    _visit(profile)
    return resolved


def match_loaded_profiles(
    spec: str,
    loaded_ids: list[str],
    all_profiles: dict[str, Profile],
) -> list[str]:
    """Match a spec ('vcs' or 'vcs/X-2025.06') against currently loaded profile IDs."""
    if spec in loaded_ids:
        return [spec]
    if "/" in spec:
        tool_name, ver = spec.split("/", 1)
        return [
            lid for lid in loaded_ids
            if lid in all_profiles
            and all_profiles[lid].name == tool_name
            and all_profiles[lid].version == ver
        ]
    matched: list[str] = []
    for lid in loaded_ids:
        if lid == spec or lid.startswith(f"{spec}/"):
            matched.append(lid)
        elif lid in all_profiles and all_profiles[lid].name == spec:
            matched.append(lid)
    return matched


def expand_bundle_unloads(
    initial_unload_ids: list[str],
    loaded_ids: list[str],
    all_profiles: dict[str, Profile],
) -> list[str]:
    """When unloading a bundle (e.g. flow/dv), also unload its loaded member tools
    that are not still required by any other remaining loaded profile.
    """
    unload_set = set(initial_unload_ids)

    def _collect_bundle_deps(pid: str, acc: set[str]) -> None:
        prof = all_profiles.get(pid)
        if not prof:
            return
        for dep_spec in prof.dependencies:
            for lid in match_loaded_profiles(dep_spec, loaded_ids, all_profiles):
                if lid not in acc:
                    acc.add(lid)
                    _collect_bundle_deps(lid, acc)

    candidate_deps: set[str] = set()
    for uid in list(initial_unload_ids):
        prof = all_profiles.get(uid)
        if prof and prof.bundle:
            _collect_bundle_deps(uid, candidate_deps)

    if not candidate_deps:
        return [lid for lid in reversed(loaded_ids) if lid in unload_set] + [
            uid for uid in initial_unload_ids if uid not in loaded_ids
        ]

    # Iteratively keep any dependency still required by profiles staying loaded
    unload_set.update(candidate_deps)
    changed = True
    while changed:
        changed = False
        staying_ids = [lid for lid in loaded_ids if lid not in unload_set]
        needed_by_staying: set[str] = set()
        for sid in staying_ids:
            sprof = all_profiles.get(sid)
            if not sprof:
                continue
            for dep_spec in sprof.dependencies:
                needed_by_staying.update(
                    match_loaded_profiles(dep_spec, loaded_ids, all_profiles)
                )
        reclaimed = candidate_deps & needed_by_staying & unload_set
        if reclaimed:
            unload_set -= reclaimed
            changed = True

    # Unload in reverse load order (dependents before dependencies)
    return [lid for lid in reversed(loaded_ids) if lid in unload_set]


def _spec_matches_profile(spec: str, profile_id: str, tool_name: str) -> bool:
    """Check if a conflict spec matches a given profile ID or tool name."""
    if spec == profile_id or spec == tool_name:
        return True
    if "/" not in spec and profile_id.startswith(f"{spec}/"):
        return True
    return False


def check_conflicts(
    to_load: list[Profile],
    currently_loaded_ids: list[str],
    all_profiles: dict[str, Profile],
) -> Optional[str]:
    """Check if loading `to_load` conflicts with currently loaded profiles or each other.

    Returns a human-readable error string if a conflict exists, or None if clean.
    """
    # Build active entries: (id, tool_name, is_bundle, conflicts_list)
    active: list[tuple[str, str, bool, list[str]]] = []
    for lid in currently_loaded_ids:
        lp = all_profiles.get(lid)
        if lp:
            active.append((lid, lp.name, lp.bundle, lp.conflicts))
        else:
            tname = lid.split("/", 1)[0] if "/" in lid else lid
            active.append((lid, tname, False, []))

    for prof in to_load:
        for other_id, other_name, other_bundle, other_conflicts in active:
            if other_id == prof.id:
                continue
            # 1. Automatic multi-version conflict for same non-bundle tool
            if not prof.bundle and not other_bundle and prof.name == other_name:
                return (
                    f"Conflict: '{prof.id}' conflicts with loaded '{other_id}'. "
                    f"Use 'ems switch {prof.id}' to switch versions."
                )
            # 2. Explicit conflicts declared on incoming profile
            for c_spec in prof.conflicts:
                if _spec_matches_profile(c_spec, other_id, other_name):
                    return f"Conflict: '{prof.id}' conflicts with loaded '{other_id}'."
            # 3. Explicit conflicts declared on already-active profile
            for c_spec in other_conflicts:
                if _spec_matches_profile(c_spec, prof.id, prof.name):
                    return f"Conflict: loaded '{other_id}' conflicts with '{prof.id}'."

        active.append((prof.id, prof.name, prof.bundle, prof.conflicts))

    return None


def get_loaded_profiles() -> list[str]:
    """Get list of currently loaded profile IDs from env."""
    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    if not loaded:
        return []
    return [p for p in loaded.split(":") if p]
