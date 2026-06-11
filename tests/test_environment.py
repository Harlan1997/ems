"""Tests for environment script generation."""
from ems.profile import Profile, EnvVar, LicenseConfig
from ems.environment import generate_load_script, generate_unload_script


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
        assert 'set -gx FOO' in script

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

    def test_unload_removes_from_loaded(self, monkeypatch):
        monkeypatch.setenv("EMS_LOADED_PROFILES", "a:b")
        profile = Profile(name="a")
        script = generate_unload_script([profile], shell="bash")
        assert 'EMS_LOADED_PROFILES' in script
