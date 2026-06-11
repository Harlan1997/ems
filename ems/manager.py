from __future__ import annotations
"""Profile Manager — discovery, loading, and three-level merging."""
from pathlib import Path
from typing import Optional
import os

from .profile import Profile, parse_profile

# Default search paths
SYSTEM_PROFILE_DIR = Path("/etc/ems/profiles")
USER_PROFILE_DIR = Path.home() / ".ems" / "profiles"


def _find_project_root() -> Optional[Path]:
    """Walk up from cwd to find a directory containing .ems/."""
    current = Path.cwd()
    for parent in [current, *current.parents]:
        if (parent / ".ems").is_dir():
            return parent
    return None


def get_profile_dirs() -> list[tuple[str, Path]]:
    """Return ordered list of (level, path) for profile directories.
    
    Order: system (lowest priority) → project → user (highest priority).
    """
    dirs: list[tuple[str, Path]] = []

    # System level
    sys_dir = Path(os.environ.get("EMS_SYSTEM_DIR", str(SYSTEM_PROFILE_DIR)))
    dirs.append(("system", sys_dir))

    # Project level
    project_root = _find_project_root()
    if project_root:
        dirs.append(("project", project_root / ".ems" / "profiles"))

    # User level
    user_dir = Path(os.environ.get("EMS_USER_DIR", str(USER_PROFILE_DIR)))
    dirs.append(("user", user_dir))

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
        for yaml_file in sorted(profile_dir.glob("*.yaml")):
            try:
                profile = parse_profile(yaml_file, level=level)
                profiles[profile.name] = profile
            except Exception:
                continue  # skip malformed profiles
        for yml_file in sorted(profile_dir.glob("*.yml")):
            try:
                profile = parse_profile(yml_file, level=level)
                profiles[profile.name] = profile
            except Exception:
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
