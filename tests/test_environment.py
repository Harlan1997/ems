"""Tests for environment script generation."""
import pytest

from ems.profile import Profile, EnvVar, LicenseConfig
from ems.environment import generate_load_script, generate_unload_script
from ems.shell import get_shell_init


class TestLoadScript:
    def test_basic_export(self):
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="FOO", value="bar")],
        )
        script = generate_load_script([profile], shell="bash")
        assert 'export FOO="bar"' in script

    def test_path_prepend(self):
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="PATH", prepend=["/opt/bin"])],
        )
        script = generate_load_script([profile], shell="bash")
        assert "/opt/bin" in script
        assert "PATH" in script
        assert "${PATH:+:$PATH}" in script

    def test_path_append_no_leading_colon(self):
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="LD_LIBRARY_PATH", append=["/opt/lib"])],
        )
        script = generate_load_script([profile], shell="bash")
        assert 'export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}/opt/lib"' in script

    def test_license_export(self):
        profile = Profile(
            name="test",
            license=LicenseConfig(
                env_var="LM_LICENSE_FILE",
                value="27000@server",
            ),
        )
        script = generate_load_script([profile], shell="bash")
        assert 'LM_LICENSE_FILE' in script
        assert '27000@server' in script

    def test_fish_shell(self):
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="FOO", value="bar")],
        )
        script = generate_load_script([profile], shell="fish")
        assert 'set -gx FOO "bar"' in script

    def test_tcsh_shell(self):
        profile = Profile(
            name="test",
            env_vars=[
                EnvVar(name="FOO", value="bar"),
                EnvVar(name="PATH", prepend=["/opt/bin"]),
            ],
            license=LicenseConfig(
                env_var="LM_LICENSE_FILE",
                value="27000@server",
            ),
        )
        script = generate_load_script([profile], shell="tcsh")
        assert "setenv FOO 'bar';" in script
        assert "setenv LM_LICENSE_FILE '27000@server';" in script
        assert "setenv EMS_LOADED_PROFILES 'test';" in script
        assert "rehash;" in script
        # Must not contain comment lines so tcsh eval "`...`" is safe
        assert not any(line.startswith("#") for line in script.splitlines())

    def test_csh_alias_matches_tcsh(self):
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="FOO", value="bar")],
        )
        assert generate_load_script([profile], shell="csh") == generate_load_script(
            [profile], shell="tcsh"
        )

    def test_unsupported_shell_raises(self):
        profile = Profile(name="test")
        with pytest.raises(ValueError, match="Unsupported shell"):
            generate_load_script([profile], shell="powershell")

    def test_multiple_profiles(self):
        p1 = Profile(name="a", env_vars=[EnvVar(name="A", value="1")])
        p2 = Profile(name="b", env_vars=[EnvVar(name="B", value="2")])
        script = generate_load_script([p1, p2], shell="bash")
        assert 'export A="1"' in script
        assert 'export B="2"' in script
        assert 'EMS_LOADED_PROFILES' in script

    def test_tracks_loaded(self):
        profile = Profile(name="test")
        script = generate_load_script([profile], shell="bash")
        assert "test" in script
        assert "EMS_LOADED_PROFILES" in script


class TestUnloadScript:
    def test_basic_unset(self, monkeypatch):
        monkeypatch.setenv("EMS_LOADED_PROFILES", "test")
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="FOO", value="bar")],
        )
        script = generate_unload_script([profile], shell="bash")
        assert 'unset FOO' in script

    def test_tcsh_unset(self, monkeypatch):
        monkeypatch.setenv("EMS_LOADED_PROFILES", "test")
        profile = Profile(
            name="test",
            env_vars=[EnvVar(name="FOO", value="bar")],
        )
        script = generate_unload_script([profile], shell="tcsh")
        assert "unsetenv FOO;" in script
        assert "unsetenv EMS_LOADED_PROFILES;" in script

    def test_unload_removes_from_loaded(self, monkeypatch):
        monkeypatch.setenv("EMS_LOADED_PROFILES", "a:b")
        profile = Profile(name="a")
        script = generate_unload_script([profile], shell="bash")
        assert 'EMS_LOADED_PROFILES' in script

    def test_unload_preserves_shared_license_from_remaining(self, monkeypatch):
        monkeypatch.setenv("EMS_LOADED_PROFILES", "a:b")
        pa = Profile(
            name="a",
            license=LicenseConfig(env_var="LM_LICENSE_FILE", value="27000@lic-a"),
        )
        pb = Profile(
            name="b",
            license=LicenseConfig(env_var="LM_LICENSE_FILE", value="27000@lic-b"),
        )
        script = generate_unload_script([pa], shell="bash", remaining_profiles=[pb])
        assert 'export LM_LICENSE_FILE="27000@lic-b"' in script
        assert "unset LM_LICENSE_FILE" not in script


class TestShellInit:
    @pytest.mark.parametrize("shell", ["bash", "zsh", "fish", "tcsh", "csh"])
    def test_supported_shells(self, shell):
        init_script = get_shell_init(shell)
        assert init_script
        assert "2>&1" not in init_script
