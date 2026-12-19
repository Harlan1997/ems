# EMS — EDA Profile Management System

A CLI tool for managing EDA (Electronic Design Automation) tool environments, inspired by `module load`. Define your EDA tool paths, environment variables, and license configurations in simple YAML profiles, then load/unload them with a single command.

## Features

- **YAML-based profiles** — Declarative configuration for EDA tools, env vars, and licenses
- **Four-level hierarchy** — System → Team → Project → User, with smart override semantics
- **Dependency resolution** — Profiles can depend on other profiles (topological sort)
- **Health checks** — Validate tool paths and license server connectivity
- **Shell integration** — Works with bash, zsh, tcsh/csh, and fish via `eval`-based env modification
- **Rich CLI output** — Beautiful tables, trees, and colored output via Rich

## Installation

```bash
# From the project directory
pip install -e .

# Or with test dependencies
pip install -e ".[dev]"
```

## Quick Start

### 1. Shell Integration

Add to your `~/.bashrc` (or `~/.zshrc` with `zsh`):

```bash
eval "$(ems shell-init bash)"
```

For tcsh / csh, add to `~/.tcshrc` (or `~/.cshrc`):

```tcsh
eval "`\ems shell-init tcsh`"
```

For fish shell, add to `~/.config/fish/config.fish`:

```fish
ems shell-init fish | source
```

### 2. Initialize a Project or Team Directory

```bash
# Project-level (.ems/profiles/ inside your project repo)
cd /path/to/your/project
ems init

# Team-level (shared NFS / Git directory across projects)
ems init --level team -p /shared/eda/soc_team/profiles --register
```

### 3. List Available Profiles

```bash
ems list
ems list --level system
ems list --level team
ems list --level project
ems list --level user
```

### 4. Load / Unload Profiles

```bash
ems load synopsys_vcs
ems load cadence_xcelium mentor_questa   # load multiple
ems loaded                                # show what's loaded
ems unload synopsys_vcs
```

### 5. Inspect a Profile

```bash
ems show synopsys_vcs
```

### 6. Health Check

```bash
ems check synopsys_vcs          # check specific profile
ems check --all                  # check all profiles
ems check --timeout 5            # custom timeout for license checks
```

### 7. Search

```bash
ems search vcs
ems search simulator
```

### 8. Create a New Profile

```bash
ems create my_new_tool              # interactive wizard (user level)
ems create my_tool --level project  # project-level profile
ems create my_tool --level team     # team-level shared profile
```

## Profile YAML Schema

```yaml
name: synopsys_vcs
version: "2023.09"
description: "Synopsys VCS - Verilog Compiler Simulator"

# EDA tools with paths and executables
tools:
  vcs:
    path: /eda/synopsys/vcs/2023.09/bin
    executable: vcs
  verdi:
    path: /eda/synopsys/verdi/2023.09/bin
    executable: verdi

# Environment variable configuration
environment:
  # Direct assignment
  VCS_HOME: /eda/synopsys/vcs/2023.09
  
  # PATH-like prepend/append
  PATH:
    prepend:
      - /eda/synopsys/vcs/2023.09/bin
      - /eda/synopsys/verdi/2023.09/bin
  LD_LIBRARY_PATH:
    prepend:
      - /eda/synopsys/vcs/2023.09/lib

# License server configuration
license:
  type: synopsyslmd        # flexlm | cdslmd | synopsyslmd
  server: license-srv.company.com
  port: 27000
  vendor_daemon_port: 27001 # optional
  feature: VCS              # optional
  env_var: SNPSLMD_LICENSE_FILE
  value: "27000@license-srv.company.com"

# Dependencies on other profiles
dependencies:
  - gcc_toolchain
```

## Four-Level Hierarchy

EMS searches for profiles in four locations, with higher levels overriding lower ones:

| Level    | Default Path                 | Priority  | Use Case                                |
|----------|------------------------------|-----------|-----------------------------------------|
| System   | `/etc/ems/profiles/`         | Lowest    | Site-wide / server defaults (admin)     |
| Team     | `/etc/ems/team/profiles/`    | Low-Mid   | Shared team/department baseline (NFS)   |
| Project  | `<project>/.ems/profiles/`   | Mid-High  | Project-specific pinned tool versions   |
| User     | `~/.ems/profiles/`           | Highest   | Personal temporary overrides            |

If the same profile name exists at multiple levels, the highest-priority version wins. This means:

- **Admins** set up server-wide defaults in `/etc/ems/profiles/` (or `system_profile_dir`)
- **Teams** share common EDA baselines in a shared folder via `EMS_TEAM_DIR` or `team_profile_dir` (supports `:`-separated multiple team paths)
- **Projects** pin exact tapeout tool versions in `<project>/.ems/profiles/`
- **Users** can personally override anything in `~/.ems/profiles/`

You can customize paths via environment variables or `ems config`:

```bash
export EMS_SYSTEM_DIR=/custom/system/path
export EMS_TEAM_DIR=/nfs/soc_team/ems/profiles:/nfs/ip_team/ems/profiles
export EMS_USER_DIR=/custom/user/path

# Or persist in ~/.ems/config.yaml:
ems config --set -k team_profile_dir -v /nfs/soc_team/ems/profiles
```

## Environment Variables

| Variable              | Description                                               |
|-----------------------|-----------------------------------------------------------|
| `EMS_SYSTEM_DIR`      | Override system profile directory                         |
| `EMS_TEAM_DIR`        | Override team profile directory (`:`-separated supported) |
| `EMS_USER_DIR`        | Override user profile directory                           |
| `EMS_CONFIG`          | Override config file path                                 |
| `EMS_LOADED_PROFILES` | Tracks currently loaded profiles (auto)                   |

## CLI Reference

| Command                        | Description                                  |
|--------------------------------|----------------------------------------------|
| `ems list [-l LEVEL]`          | List available profiles                      |
| `ems show <name>`              | Show profile details                         |
| `ems load <name> [...]`        | Load profile(s) into current shell           |
| `ems unload <name> [...]`      | Unload profile(s) from current shell         |
| `ems loaded`                   | Show currently loaded profiles               |
| `ems check [name] [--all]`     | Run health checks                            |
| `ems init [-p PATH]`           | Initialize project .ems/ directory           |
| `ems create <name> [-l LEVEL]` | Create new profile interactively             |
| `ems search <keyword>`         | Search profiles by name/description          |
| `ems shell-init <shell>`       | Output shell integration script              |
| `ems config [--set -k KEY -v]` | Show or modify EMS configuration             |
| `ems --version`                | Show version                                 |

## Running Tests

```bash
pip install pytest
pytest tests/ -v
```

## License

MIT
