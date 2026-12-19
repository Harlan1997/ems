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

        monkeypatch.setenv("EMS_CONFIG", str(tmp_path / "no_cfg.yaml"))
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "no_sys"))
        monkeypatch.setenv("EMS_TEAM_DIR", str(tmp_path / "no_team"))
        monkeypatch.setenv("EMS_USER_DIR", str(tmp_path / "no_user"))
        monkeypatch.chdir(tmp_path)

        profiles = discover_profiles()
        assert "proj_tool" in profiles
        assert profiles["proj_tool"].level == "project"

    def test_four_level_priority_chain(self, tmp_path, monkeypatch):
        sys_dir = tmp_path / "system"
        team_dir = tmp_path / "team"
        proj_root = tmp_path / "proj"
        proj_dir = proj_root / ".ems" / "profiles"
        user_dir = tmp_path / "user"
        for d in (sys_dir, team_dir, proj_dir, user_dir):
            d.mkdir(parents=True)

        # system-only
        _create_profile(sys_dir, "t_sys", version="1.0")
        # team overrides system
        _create_profile(sys_dir, "t_team", version="1.0")
        _create_profile(team_dir, "t_team", version="2.0")
        # project overrides team & system
        _create_profile(sys_dir, "t_proj", version="1.0")
        _create_profile(team_dir, "t_proj", version="2.0")
        _create_profile(proj_dir, "t_proj", version="3.0")
        # user overrides project, team & system
        _create_profile(sys_dir, "t_user", version="1.0")
        _create_profile(team_dir, "t_user", version="2.0")
        _create_profile(proj_dir, "t_user", version="3.0")
        _create_profile(user_dir, "t_user", version="4.0")

        monkeypatch.setenv("EMS_CONFIG", str(tmp_path / "no_cfg.yaml"))
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(sys_dir))
        monkeypatch.setenv("EMS_TEAM_DIR", str(team_dir))
        monkeypatch.setenv("EMS_USER_DIR", str(user_dir))
        monkeypatch.chdir(proj_root)

        profiles = discover_profiles()
        assert profiles["t_sys"].level == "system"
        assert profiles["t_sys"].version == "1.0"
        assert profiles["t_team"].level == "team"
        assert profiles["t_team"].version == "2.0"
        assert profiles["t_proj"].level == "project"
        assert profiles["t_proj"].version == "3.0"
        assert profiles["t_user"].level == "user"
        assert profiles["t_user"].version == "4.0"

    def test_multi_team_dirs_and_config_fallback(self, tmp_path, monkeypatch):
        team_common = tmp_path / "team_common"
        team_sub = tmp_path / "team_sub"
        team_common.mkdir()
        team_sub.mkdir()

        _create_profile(team_common, "vcs", version="2023.09")
        _create_profile(team_common, "common_only", version="1.0")
        _create_profile(team_sub, "vcs", version="2025.06")

        cfg_file = tmp_path / "config.yaml"
        with open(cfg_file, "w") as f:
            yaml.dump({"team_profile_dir": f"{team_common}:{team_sub}"}, f)

        monkeypatch.setenv("EMS_CONFIG", str(cfg_file))
        monkeypatch.delenv("EMS_TEAM_DIR", raising=False)
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "no_sys"))
        monkeypatch.setenv("EMS_USER_DIR", str(tmp_path / "no_user"))
        monkeypatch.chdir(tmp_path)

        profiles = discover_profiles()
        assert profiles["common_only"].level == "team"
        assert profiles["vcs"].level == "team"
        assert profiles["vcs"].version == "2025.06"

    def test_home_ems_not_treated_as_project_root(self, tmp_path, monkeypatch):
        fake_home = tmp_path / "home"
        user_profiles = fake_home / ".ems" / "profiles"
        sub_repo = fake_home / "workspace" / "some_repo"
        user_profiles.mkdir(parents=True)
        sub_repo.mkdir(parents=True)

        _create_profile(user_profiles, "my_vcs", version="1.0")

        monkeypatch.setenv("HOME", str(fake_home))
        monkeypatch.setenv("EMS_CONFIG", str(fake_home / ".ems" / "config.yaml"))
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "no_sys"))
        monkeypatch.setenv("EMS_TEAM_DIR", str(tmp_path / "no_team"))
        monkeypatch.setenv("EMS_USER_DIR", str(user_profiles))
        monkeypatch.chdir(sub_repo)

        from ems.manager import _find_project_root
        assert _find_project_root() is None
        profiles = discover_profiles()
        assert profiles["my_vcs"].level == "user"


class TestTeamCliCommands:
    def test_init_team_and_list_team(self, tmp_path, monkeypatch):
        from click.testing import CliRunner
        from ems.cli import cli

        team_dir = tmp_path / "soc_team_profiles"
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setenv("EMS_CONFIG", str(cfg_file))
        monkeypatch.delenv("EMS_TEAM_DIR", raising=False)
        monkeypatch.setenv("EMS_SYSTEM_DIR", str(tmp_path / "no_sys"))
        monkeypatch.setenv("EMS_USER_DIR", str(tmp_path / "no_user"))
        monkeypatch.chdir(tmp_path)

        runner = CliRunner()
        res_init = runner.invoke(
            cli, ["init", "--level", "team", "-p", str(team_dir), "--register"]
        )
        assert res_init.exit_code == 0, res_init.output
        assert (team_dir / "example.yaml").is_file()

        profiles = discover_profiles()
        assert "example_tool" in profiles
        assert profiles["example_tool"].level == "team"

        res_list = runner.invoke(cli, ["list", "--level", "team"])
        assert res_list.exit_code == 0
        assert "example_tool" in res_list.output
        assert "team" in res_list.output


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
