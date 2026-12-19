from __future__ import annotations
"""Profile Manager — discovery, loading, and four-level merging."""
from pathlib import Path
from typing import Optional
import os
import sys

from .config import load_config
from .profile import Profile, parse_profile

# Default search paths
SYSTEM_PROFILE_DIR = Path("/etc/ems/profiles")
TEAM_PROFILE_DIR = Path("/etc/ems/team/profiles")
USER_PROFILE_DIR = Path.home() / ".ems" / "profiles"

PROFILE_LEVELS = ("system", "team", "project", "user")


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
    """Return ordered list of (level, path) for profile directories.

    Order: system (lowest priority) → team → project → user (highest priority).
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

    # 4. User level (highest priority)
    dirs.append(("user", get_user_profile_dir()))

    return dirs


def discover_profiles() -> dict[str, Profile]:
    """Discover all profiles across all levels.
    
    Returns a dict of name → Profile, with higher-priority levels
    overriding lower-priority ones.
    """
    profiles: dict[str, Profile] = {}

    for level, profile_dir in get_profile_dirs():
        if not profile_dir.is_dir():
            continue
        for pattern in ("*.yaml", "*.yml"):
            for yaml_file in sorted(profile_dir.glob(pattern)):
                try:
                    profile = parse_profile(yaml_file, level=level)
                    profiles[profile.name] = profile
                except Exception as exc:
                    print(
                        f"Warning: skipping malformed profile {yaml_file}: {exc}",
                        file=sys.stderr,
                    )
                    continue

    return profiles


def find_profile(name: str) -> Optional[Profile]:
    """Find a specific profile by name, respecting priority."""
    profiles = discover_profiles()
    return profiles.get(name)


def resolve_dependencies(profile: Profile, all_profiles: dict[str, Profile]) -> list[Profile]:
    """Resolve profile dependencies in topological order.
    
    Returns list of profiles to load, dependencies first.
    Raises ValueError on circular dependencies.
    """
    resolved: list[Profile] = []
    seen: set[str] = set()
    visiting: set[str] = set()

    def _visit(p: Profile) -> None:
        if p.name in seen:
            return
        if p.name in visiting:
            raise ValueError(f"Circular dependency detected: {p.name}")
        visiting.add(p.name)
        for dep_name in p.dependencies:
            dep = all_profiles.get(dep_name)
            if dep is None:
                raise ValueError(f"Dependency '{dep_name}' not found (required by '{p.name}')")
            _visit(dep)
        visiting.discard(p.name)
        seen.add(p.name)
        resolved.append(p)

    _visit(profile)
    return resolved


def get_loaded_profiles() -> list[str]:
    """Get list of currently loaded profile names from env."""
    loaded = os.environ.get("EMS_LOADED_PROFILES", "")
    if not loaded:
        return []
    return [p for p in loaded.split(":") if p]
