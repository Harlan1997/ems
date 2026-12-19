"""End-to-end integration tests running EMS inside real bash and tcsh subshells."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


BASH_BIN = shutil.which("bash")
TCSH_BIN = shutil.which("tcsh")


def _setup_test_profiles(tmp_path: Path) -> tuple[Path, Path]:
    """Create a temporary ems wrapper executable and test YAML profiles."""
    bin_dir = tmp_path / "ems_bin"
    bin_dir.mkdir()
    ems_exe = bin_dir / "ems"
    repo_root = Path(__file__).resolve().parent.parent
    ems_exe.write_text(
        f"#!{sys.executable}\n"
        f"import sys\n"
        f"sys.path.insert(0, {str(repo_root)!r})\n"
        f"from ems.cli import cli\n"
        f"cli()\n"
    )
    ems_exe.chmod(0o755)

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()

    base_tool_dir = tmp_path / "opt" / "gcc" / "bin"
    base_tool_dir.mkdir(parents=True)
    vcs_bin = tmp_path / "eda" / "vcs" / "bin"
    vcs_bin64 = tmp_path / "eda" / "vcs" / "bin64"
    vcs_lib = tmp_path / "eda" / "vcs" / "lib"
    vcs_bin.mkdir(parents=True)
    vcs_bin64.mkdir(parents=True)
    vcs_lib.mkdir(parents=True)

    # Create dummy executable in vcs_bin to verify PATH + tcsh rehash work
    dummy_vcs = vcs_bin / "fake_vcs_exec"
    dummy_vcs.write_text("#!/bin/sh\necho FAKE_VCS_OK\n")
    dummy_vcs.chmod(0o755)

    gcc_profile = {
        "name": "gcc_base",
        "version": "12.2",
        "description": "GCC base toolchain",
        "environment": {
            "GCC_HOME": str(tmp_path / "opt" / "gcc"),
            "PATH": {"prepend": [str(base_tool_dir)]},
        },
        "license": {
            "type": "flexlm",
            "server": "lic-base.local",
            "port": 27000,
            "env_var": "SNPSLMD_LICENSE_FILE",
            "value": "27000@lic-base.local",
        },
    }

    vcs_profile = {
        "name": "synopsys_vcs",
        "version": "2025.06",
        "description": "Synopsys VCS simulator",
        "environment": {
            "VCS_HOME": str(tmp_path / "eda" / "vcs"),
            "SPECIAL_FLAGS": 'mode="fast" $literal !bang',
            "PATH": {"prepend": [str(vcs_bin)]},
            "LD_LIBRARY_PATH": {"append": [str(vcs_lib)]},
        },
        "license": {
            "type": "synopsyslmd",
            "server": "lic-vcs.local",
            "port": 27000,
            "env_var": "SNPSLMD_LICENSE_FILE",
            "value": "27000@lic-vcs.local",
        },
        "dependencies": ["gcc_base"],
    }

    with open(profiles_dir / "gcc_base.yaml", "w") as f:
        yaml.dump(gcc_profile, f, sort_keys=False)
    with open(profiles_dir / "synopsys_vcs.yaml", "w") as f:
        yaml.dump(vcs_profile, f, sort_keys=False)

    return bin_dir, profiles_dir


def _base_env(tmp_path: Path, bin_dir: Path, profiles_dir: Path) -> dict[str, str]:
    vcs_bin64 = str(tmp_path / "eda" / "vcs" / "bin64")
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{vcs_bin64}:/usr/bin:/bin"
    env["EMS_USER_DIR"] = str(profiles_dir)
    env["EMS_SYSTEM_DIR"] = str(tmp_path / "no_system")
    env["EMS_CONFIG"] = str(tmp_path / "config.yaml")
    env.pop("EMS_LOADED_PROFILES", None)
    env.pop("LD_LIBRARY_PATH", None)
    env.pop("VCS_HOME", None)
    env.pop("GCC_HOME", None)
    env.pop("SNPSLMD_LICENSE_FILE", None)
    env.pop("SPECIAL_FLAGS", None)
    return env


@pytest.mark.skipif(BASH_BIN is None, reason="bash not available")
class TestBashLiveIntegration:
    def test_load_unload_and_commands_in_bash(self, tmp_path):
        bin_dir, profiles_dir = _setup_test_profiles(tmp_path)
        env = _base_env(tmp_path, bin_dir, profiles_dir)

        script = r'''
set -e
eval "$(ems shell-init bash)"

ems --version >/dev/null
ems load --help >/dev/null
ems load synopsys_vcs --dry-run

ems load synopsys_vcs
echo "VCS_HOME=$VCS_HOME"
echo "GCC_HOME=$GCC_HOME"
echo "SPECIAL_FLAGS=$SPECIAL_FLAGS"
echo "LIC=$SNPSLMD_LICENSE_FILE"
echo "LOADED=$EMS_LOADED_PROFILES"
echo "LD=$LD_LIBRARY_PATH"
echo "EXEC=$(fake_vcs_exec)"

# Unload synopsys_vcs while gcc_base remains loaded
ems unload synopsys_vcs
echo "AFTER1_VCS=${VCS_HOME:-<unset>}"
echo "AFTER1_GCC=$GCC_HOME"
echo "AFTER1_LIC=$SNPSLMD_LICENSE_FILE"
echo "AFTER1_LOADED=$EMS_LOADED_PROFILES"
echo "AFTER1_LD=${LD_LIBRARY_PATH:-<unset>}"
echo "AFTER1_PATH=$PATH"

# Unload gcc_base as well
ems unload gcc_base
echo "AFTER2_GCC=${GCC_HOME:-<unset>}"
echo "AFTER2_LIC=${SNPSLMD_LICENSE_FILE:-<unset>}"
echo "AFTER2_LOADED=${EMS_LOADED_PROFILES:-<unset>}"

# Loading nonexistent profile must return non-zero exit code
if ems load does_not_exist; then
    echo "UNEXPECTED_SUCCESS"
    exit 1
else
    echo "MISSING_FAILED_OK"
fi
'''
        res = subprocess.run(
            [BASH_BIN, "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        assert "command not found" not in res.stderr

        lines = dict(
            line.split("=", 1)
            for line in res.stdout.splitlines()
            if "=" in line
        )
        assert lines["VCS_HOME"] == str(tmp_path / "eda" / "vcs")
        assert lines["GCC_HOME"] == str(tmp_path / "opt" / "gcc")
        assert lines["SPECIAL_FLAGS"] == 'mode="fast" $literal !bang'
        assert lines["LIC"] == "27000@lic-vcs.local"
        assert lines["LOADED"] == "gcc_base:synopsys_vcs"
        # No leading or trailing colon when LD_LIBRARY_PATH was initially unset
        assert lines["LD"] == str(tmp_path / "eda" / "vcs" / "lib")
        assert lines["EXEC"] == "FAKE_VCS_OK"

        # After unloading synopsys_vcs:
        # 1) VCS_HOME & LD_LIBRARY_PATH unset
        # 2) Shared SNPSLMD_LICENSE_FILE restored to gcc_base's license
        # 3) Prefix-overlapping /eda/vcs/bin64 preserved intact in PATH!
        assert lines["AFTER1_VCS"] == "<unset>"
        assert lines["AFTER1_GCC"] == str(tmp_path / "opt" / "gcc")
        assert lines["AFTER1_LIC"] == "27000@lic-base.local"
        assert lines["AFTER1_LOADED"] == "gcc_base"
        assert lines["AFTER1_LD"] == "<unset>"
        after1_paths = lines["AFTER1_PATH"].split(":")
        assert str(tmp_path / "eda" / "vcs" / "bin") not in after1_paths
        assert str(tmp_path / "eda" / "vcs" / "bin64") in after1_paths

        assert lines["AFTER2_GCC"] == "<unset>"
        assert lines["AFTER2_LIC"] == "<unset>"
        assert lines["AFTER2_LOADED"] == "<unset>"
        assert "MISSING_FAILED_OK" in res.stdout


@pytest.mark.skipif(TCSH_BIN is None, reason="tcsh not available")
class TestTcshLiveIntegration:
    def test_load_unload_and_commands_in_tcsh(self, tmp_path):
        bin_dir, profiles_dir = _setup_test_profiles(tmp_path)
        env = _base_env(tmp_path, bin_dir, profiles_dir)

        script = r'''
set histchars = "\!^"
eval "`\ems shell-init tcsh`"

ems --version
if ( $status != 0 ) exit 1
ems load --help
if ( $status != 0 ) exit 1
ems load synopsys_vcs --dry-run
if ( $status != 0 ) exit 1

ems load synopsys_vcs
if ( $status != 0 ) exit 1

echo "VCS_HOME=$VCS_HOME"
echo "GCC_HOME=$GCC_HOME"
echo "SPECIAL_FLAGS=$SPECIAL_FLAGS:q"
echo "LIC=$SNPSLMD_LICENSE_FILE"
echo "LOADED=$EMS_LOADED_PROFILES"
echo "LD=$LD_LIBRARY_PATH"
echo "EXEC=`fake_vcs_exec`"

ems unload synopsys_vcs
if ( $status != 0 ) exit 1

echo "AFTER1_VCS_SET=$?VCS_HOME"
echo "AFTER1_GCC=$GCC_HOME"
echo "AFTER1_LIC=$SNPSLMD_LICENSE_FILE"
echo "AFTER1_LOADED=$EMS_LOADED_PROFILES"
echo "AFTER1_LD_SET=$?LD_LIBRARY_PATH"
echo "AFTER1_PATH=$PATH"

ems unload gcc_base
if ( $status != 0 ) exit 1

echo "AFTER2_GCC_SET=$?GCC_HOME"
echo "AFTER2_LIC_SET=$?SNPSLMD_LICENSE_FILE"
echo "AFTER2_LOADED_SET=$?EMS_LOADED_PROFILES"

ems load does_not_exist
if ( $status != 0 ) then
    echo "MISSING_FAILED_OK"
else
    echo "UNEXPECTED_SUCCESS"
    exit 1
endif
echo "HISTCHARS=$histchars:q"
'''
        res = subprocess.run(
            [TCSH_BIN, "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        assert "Command not found" not in res.stderr
        assert "Undefined variable" not in res.stderr

        lines = dict(
            line.split("=", 1)
            for line in res.stdout.splitlines()
            if "=" in line
        )
        assert lines["VCS_HOME"] == str(tmp_path / "eda" / "vcs")
        assert lines["GCC_HOME"] == str(tmp_path / "opt" / "gcc")
        assert lines["SPECIAL_FLAGS"] == 'mode="fast" $literal !bang'
        assert lines["LIC"] == "27000@lic-vcs.local"
        assert lines["LOADED"] == "gcc_base:synopsys_vcs"
        assert lines["LD"] == str(tmp_path / "eda" / "vcs" / "lib")
        assert lines["EXEC"] == "FAKE_VCS_OK"

        assert lines["AFTER1_VCS_SET"] == "0"
        assert lines["AFTER1_GCC"] == str(tmp_path / "opt" / "gcc")
        assert lines["AFTER1_LIC"] == "27000@lic-base.local"
        assert lines["AFTER1_LOADED"] == "gcc_base"
        assert lines["AFTER1_LD_SET"] == "0"
        after1_paths = lines["AFTER1_PATH"].split(":")
        assert str(tmp_path / "eda" / "vcs" / "bin") not in after1_paths
        assert str(tmp_path / "eda" / "vcs" / "bin64") in after1_paths

        assert lines["AFTER2_GCC_SET"] == "0"
        assert lines["AFTER2_LIC_SET"] == "0"
        assert lines["AFTER2_LOADED_SET"] == "0"
        assert lines["HISTCHARS"] == "!^"
        assert "MISSING_FAILED_OK" in res.stdout
