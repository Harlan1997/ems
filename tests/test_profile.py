"""Tests for profile parsing."""
from pathlib import Path

import pytest
import yaml

from ems.profile import parse_profile, Profile, ToolEntry, EnvVar


def _write_yaml(tmp_path: Path, name: str, data: dict) -> Path:
    filepath = tmp_path / f"{name}.yaml"
    with open(filepath, 'w') as f:
        yaml.dump(data, f)
    return filepath


class TestParseProfile:
    def test_basic_profile(self, tmp_path):
        data = {
            "name": "test_tool",
            "version": "1.0",
            "description": "A test tool",
            "tools": {
                "mytool": {
                    "path": "/opt/tools/bin",
                    "executable": "mytool"
                }
            },
            "environment": {
                "TOOL_HOME": "/opt/tools",
            },
            "dependencies": [],
        }
        filepath = _write_yaml(tmp_path, "test_tool", data)
        profile = parse_profile(filepath, level="user")

        assert profile.name == "test_tool"
        assert profile.version == "1.0"
        assert profile.level == "user"
        assert len(profile.tools) == 1
        assert profile.tools[0].name == "mytool"
        assert profile.tools[0].path == "/opt/tools/bin"

    def test_env_vars_prepend(self, tmp_path):
        data = {
            "name": "test",
            "environment": {
                "PATH": {
                    "prepend": ["/opt/bin", "/usr/local/bin"]
                }
            },
        }
        filepath = _write_yaml(tmp_path, "test", data)
        profile = parse_profile(filepath)

        assert len(profile.env_vars) == 1
        assert profile.env_vars[0].name == "PATH"
        assert profile.env_vars[0].prepend == ["/opt/bin", "/usr/local/bin"]

    def test_license_config(self, tmp_path):
        data = {
            "name": "lic_test",
            "license": {
                "type": "flexlm",
                "server": "lic.example.com",
                "port": 27000,
                "env_var": "LM_LICENSE_FILE",
                "value": "27000@lic.example.com",
            }
        }
        filepath = _write_yaml(tmp_path, "lic_test", data)
        profile = parse_profile(filepath)

        assert profile.license is not None
        assert profile.license.server == "lic.example.com"
        assert profile.license.port == 27000

    def test_empty_profile_raises(self, tmp_path):
        filepath = tmp_path / "empty.yaml"
        filepath.write_text("")
        with pytest.raises(ValueError):
            parse_profile(filepath)

    def test_dependencies(self, tmp_path):
        data = {
            "name": "dep_test",
            "dependencies": ["gcc_toolchain", "python3"],
        }
        filepath = _write_yaml(tmp_path, "dep_test", data)
        profile = parse_profile(filepath)

        assert profile.dependencies == ["gcc_toolchain", "python3"]

    def test_string_env_var(self, tmp_path):
        data = {
            "name": "str_test",
            "environment": {
                "MY_VAR": "/some/path",
            },
        }
        filepath = _write_yaml(tmp_path, "str_test", data)
        profile = parse_profile(filepath)

        assert len(profile.env_vars) == 1
        assert profile.env_vars[0].value == "/some/path"

    def test_name_from_filename(self, tmp_path):
        data = {"version": "1.0"}
        filepath = _write_yaml(tmp_path, "auto_name", data)
        profile = parse_profile(filepath)
        assert profile.name == "auto_name"
