from __future__ import annotations
"""EMS global configuration."""
from pathlib import Path
import yaml
import os


DEFAULT_CONFIG = {
    "default_shell": "bash",
    "system_profile_dir": "",
    "team_profile_dir": "",
    "license_check_timeout": 3.0,
    "color_output": True,
    "verbose": False,
}


def get_config_path() -> Path:
    """Get the EMS config file path."""
    return Path(os.environ.get("EMS_CONFIG", str(Path.home() / ".ems" / "config.yaml")))


def load_config() -> dict:
    """Load EMS configuration."""
    config = dict(DEFAULT_CONFIG)
    config_path = get_config_path()
    if config_path.is_file():
        with open(config_path, 'r') as f:
            user_config = yaml.safe_load(f) or {}
        config.update(user_config)
    return config


def save_config(config: dict) -> None:
    """Save EMS configuration."""
    config_path = get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with open(config_path, 'w') as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)
