"""Tests for profile manager."""
from pathlib import Path

import pytest
import yaml

from ems.manager import discover_profiles, resolve_dependencies
from ems.profile import Profile


def _create_profile(directory: Path, name: str, **kwargs) -> Path:
    data = {"name": name, **kwargs}
    filepath = directory / f"{name}.yaml"
    with open(filepath, 'w') as f:
        yaml.dump(data, f)
    return filepath


class TestDiscoverProfiles:
    def test_discover_from_user_dir(self, tmp_path, monkeypatch):
        profiles_dir = tmp_path / "profiles"
        profiles_dir.mkdir()
        _create_profile(profiles_dir, "tool_a", version="1.0", description="Tool A")
        _create_profile(profiles_dir, "tool_b", version="2.0", description="Tool B")

        monkeypatch.setenv("EMS_USER_DIR", str(profiles_dir))
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "nonexistent"))
        monkeypatch.chdir(tmp_path)  # no .ems/ here

        profiles = discover_profiles()
        assert "tool_a" in profiles
        assert "tool_b" in profiles

    def test_user_overrides_system(self, tmp_path, monkeypatch):
        sys_dir = tmp_path / "system"
        sys_dir.mkdir()
        user_dir = tmp_path / "user"
        user_dir.mkdir()

        _create_profile(sys_dir, "shared", version="1.0", description="System")
        _create_profile(user_dir, "shared", version="2.0", description="User")

        monkeypatch.setenv("EMS_SYSTEM_DIR", str(sys_dir))
        monkeypatch.setenv("EMS_USER_DIR", str(user_dir))
        monkeypatch.chdir(tmp_path)

        profiles = discover_profiles()
        assert profiles["shared"].version == "2.0"
        assert profiles["shared"].level == "user"

    def test_project_level(self, tmp_path, monkeypatch):
        # Create project .ems/profiles/
        proj_dir = tmp_path / ".ems" / "profiles"
        proj_dir.mkdir(parents=True)
        _create_profile(proj_dir, "proj_tool", version="3.0")

        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "no_sys"))
        monkeypatch.setenv("EMS_USER_DIR", str(tmp_path / "no_user"))
        monkeypatch.chdir(tmp_path)

        profiles = discover_profiles()
        assert "proj_tool" in profiles
        assert profiles["proj_tool"].level == "project"


class TestResolveDependencies:
    def test_no_dependencies(self):
        p = Profile(name="a")
        result = resolve_dependencies(p, {"a": p})
        assert result == [p]

    def test_simple_dependency(self):
        dep = Profile(name="dep")
        main = Profile(name="main", dependencies=["dep"])
        all_p = {"dep": dep, "main": main}
        result = resolve_dependencies(main, all_p)
        assert result == [dep, main]

    def test_chain_dependency(self):
        a = Profile(name="a")
        b = Profile(name="b", dependencies=["a"])
        c = Profile(name="c", dependencies=["b"])
        all_p = {"a": a, "b": b, "c": c}
        result = resolve_dependencies(c, all_p)
        assert result == [a, b, c]

    def test_circular_dependency(self):
        a = Profile(name="a", dependencies=["b"])
        b = Profile(name="b", dependencies=["a"])
        with pytest.raises(ValueError, match="Circular"):
            resolve_dependencies(a, {"a": a, "b": b})

    def test_missing_dependency(self):
        p = Profile(name="p", dependencies=["missing"])
        with pytest.raises(ValueError, match="not found"):
            resolve_dependencies(p, {"p": p})
