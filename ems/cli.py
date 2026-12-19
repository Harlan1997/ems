from __future__ import annotations
"""EMS CLI — EDA Profile Management System."""
import os
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree
from rich import box

from . import __version__
from .profile import Profile, parse_profile
from .manager import (
    PROFILE_LEVELS,
    discover_profiles,
    find_profile,
    get_loaded_profiles,
    get_profile_dirs,
    get_team_profile_dirs,
    get_user_profile_dir,
    has_configured_team_dir,
    resolve_dependencies,
)
from .environment import generate_load_script, generate_unload_script
from .checker import check_profile, ProfileCheckReport, CheckResult
from .shell import SUPPORTED_SHELLS, get_shell_init
from .config import load_config, save_config, get_config_path

console = Console(stderr=True)
stdout_console = Console()


def _resolve_shell(shell: str | None) -> str:
    """Resolve target shell from explicit option or config default."""
    if shell:
        return shell
    cfg_shell = str(load_config().get("default_shell", "bash"))
    return cfg_shell if cfg_shell in SUPPORTED_SHELLS else "bash"


LEVEL_COLORS = {
    "system": "bright_blue",
    "team": "bright_cyan",
    "project": "bright_yellow",
    "user": "bright_green",
}

LEVEL_ICONS = {
    "system": "🖥️ ",
    "team": "👥",
    "project": "📁",
    "user": "👤",
}


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="ems")
@click.pass_context
def cli(ctx: click.Context) -> None:
    """EMS — EDA Profile Management System.
    
    Manage EDA tool environments with YAML profiles.
    Similar to 'module load' but designed for EDA workflows.
    """
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@cli.command("list")
@click.option("--level", "-l", type=click.Choice([*PROFILE_LEVELS, "all"]),
              default="all", help="Filter by profile level.")
def list_profiles(level: str) -> None:
    """List all available profiles."""
    profiles = discover_profiles()
    loaded = get_loaded_profiles()

    if not profiles:
        console.print("[dim]No profiles found. Run 'ems init' to set up project profiles.[/dim]")
        console.print()
        _print_search_paths()
        return

    table = Table(
        title="📦 Available Profiles",
        box=box.ROUNDED,
        show_lines=False,
        title_style="bold bright_white",
        border_style="dim",
    )
    table.add_column("Status", width=3, justify="center")
    table.add_column("Name", style="bold")
    table.add_column("Version", style="dim")
    table.add_column("Level", width=10)
    table.add_column("Description", style="dim italic")

    shown_count = 0
    for name, profile in sorted(profiles.items()):
        if level != "all" and profile.level != level:
            continue
        shown_count += 1

        status = "[bold green]●[/]" if name in loaded else "[dim]○[/]"
        level_color = LEVEL_COLORS.get(profile.level, "white")
        level_icon = LEVEL_ICONS.get(profile.level, "")
        level_text = f"{level_icon} [{level_color}]{profile.level}[/]"

        table.add_row(
            status,
            name,
            profile.version or "-",
            level_text,
            profile.description or "-",
        )

    console.print(table)
    console.print(f"\n  [dim]Showing {shown_count} profile(s). "
                  f"Loaded: {len(loaded)}[/dim]")


@cli.command("show")
@click.argument("name")
def show_profile(name: str) -> None:
    """Show detailed information about a profile."""
    profile = find_profile(name)
    if not profile:
        console.print(f"[red]✗ Profile '{name}' not found.[/red]")
        raise SystemExit(1)

    level_color = LEVEL_COLORS.get(profile.level, "white")

    # Header
    header = Text()
    header.append(f"{profile.name}", style="bold bright_white")
    if profile.version:
        header.append(f" v{profile.version}", style="dim")
    header.append(f"\n{profile.description}", style="italic")

    console.print(Panel(
        header,
        title=f"{LEVEL_ICONS.get(profile.level, '')} [{level_color}]{profile.level}[/] profile",
        border_style=level_color,
        box=box.ROUNDED,
    ))

    # Source file
    console.print(f"  [dim]Source:[/] {profile.source_path}")
    console.print()

    # Tools
    if profile.tools:
        tree = Tree("🔧 [bold]Tools[/bold]")
        for tool in profile.tools:
            branch = tree.add(f"[cyan]{tool.name}[/cyan]")
            branch.add(f"[dim]Path:[/dim] {tool.path}")
            if tool.executable:
                branch.add(f"[dim]Executable:[/dim] {tool.executable}")
        console.print(tree)
        console.print()

    # Environment Variables
    if profile.env_vars:
        tree = Tree("🌍 [bold]Environment Variables[/bold]")
        for var in profile.env_vars:
            if var.value is not None:
                tree.add(f"[yellow]{var.name}[/yellow] = [dim]{var.value}[/dim]")
            else:
                branch = tree.add(f"[yellow]{var.name}[/yellow]")
                for p in var.prepend:
                    branch.add(f"[green]+ prepend:[/green] [dim]{p}[/dim]")
                for p in var.append:
                    branch.add(f"[blue]+ append:[/blue] [dim]{p}[/dim]")
        console.print(tree)
        console.print()

    # License
    if profile.license:
        lic = profile.license
        tree = Tree("🔑 [bold]License[/bold]")
        tree.add(f"[dim]Type:[/dim] {lic.type}")
        tree.add(f"[dim]Server:[/dim] {lic.server}:{lic.port}")
        if lic.vendor_daemon_port:
            tree.add(f"[dim]Vendor Port:[/dim] {lic.vendor_daemon_port}")
        tree.add(f"[dim]Env Var:[/dim] {lic.env_var} = {lic.value}")
        if lic.feature:
            tree.add(f"[dim]Feature:[/dim] {lic.feature}")
        console.print(tree)
        console.print()

    # Dependencies
    if profile.dependencies:
        tree = Tree("🔗 [bold]Dependencies[/bold]")
        for dep in profile.dependencies:
            tree.add(f"[magenta]{dep}[/magenta]")
        console.print(tree)


@cli.command("load")
@click.argument("names", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell (defaults to config default_shell or bash).")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
def load_profiles(names: tuple[str, ...], shell: str | None, dry_run: bool) -> None:
    """Load one or more profiles into the current shell."""
    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()
    to_load: list[Profile] = []

    for name in names:
        profile = all_profiles.get(name)
        if not profile:
            console.print(f"[red]✗ Profile '{name}' not found.[/red]")
            raise SystemExit(1)

        if name in loaded:
            console.print(f"[yellow]⚠ Profile '{name}' is already loaded.[/yellow]")
            continue

        try:
            deps = resolve_dependencies(profile, all_profiles)
            for dep in deps:
                if dep.name not in [p.name for p in to_load] and dep.name not in loaded:
                    to_load.append(dep)
        except ValueError as e:
            console.print(f"[red]✗ {e}[/red]")
            raise SystemExit(1)

    if not to_load:
        return

    script = generate_load_script(to_load, target_shell)

    if dry_run:
        console.print(Panel(script, title="Dry Run", border_style="yellow"))
    else:
        # Output to stdout for eval
        print(script)
        for p in to_load:
            console.print(f"[green]✓ Loaded:[/green] {p.name}")


@cli.command("unload")
@click.argument("names", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell (defaults to config default_shell or bash).")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
def unload_profiles(names: tuple[str, ...], shell: str | None, dry_run: bool) -> None:
    """Unload one or more profiles from the current shell."""
    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()
    to_unload: list[Profile] = []
    unloading_names: set[str] = set()

    for name in names:
        if name not in loaded:
            console.print(f"[yellow]⚠ Profile '{name}' is not loaded.[/yellow]")
            continue
        if name in unloading_names:
            continue
        profile = all_profiles.get(name) or Profile(name=name)
        to_unload.append(profile)
        unloading_names.add(name)

    if not to_unload:
        return

    remaining_profiles = [
        all_profiles[n] for n in loaded
        if n not in unloading_names and n in all_profiles
    ]
    script = generate_unload_script(
        to_unload,
        target_shell,
        remaining_profiles=remaining_profiles,
    )
    if dry_run:
        console.print(Panel(script, title="Dry Run", border_style="yellow"))
    else:
        print(script)
        for p in to_unload:
            console.print(f"[red]✗ Unloaded:[/red] {p.name}")


@cli.command("loaded")
def loaded_profiles() -> None:
    """Show currently loaded profiles."""
    loaded = get_loaded_profiles()
    if not loaded:
        console.print("[dim]No profiles currently loaded.[/dim]")
        return

    all_profiles = discover_profiles()

    table = Table(
        title="🔋 Loaded Profiles",
        box=box.ROUNDED,
        border_style="dim",
        title_style="bold bright_white",
    )
    table.add_column("#", style="dim", width=3)
    table.add_column("Name", style="bold")
    table.add_column("Version", style="dim")
    table.add_column("Level")
    table.add_column("Description", style="dim italic")

    for i, name in enumerate(loaded, 1):
        profile = all_profiles.get(name)
        if profile:
            level_color = LEVEL_COLORS.get(profile.level, "white")
            table.add_row(
                str(i),
                name,
                profile.version or "-",
                f"[{level_color}]{profile.level}[/]",
                profile.description or "-",
            )
        else:
            table.add_row(str(i), name, "-", "[red]unknown[/]", "Profile definition not found")

    console.print(table)


@cli.command("check")
@click.argument("names", nargs=-1)
@click.option("--timeout", "-t", default=3.0, help="License check timeout in seconds.")
@click.option("--all", "check_all", is_flag=True, help="Check all profiles.")
def check(names: tuple[str, ...], timeout: float, check_all: bool) -> None:
    """Run health checks on profiles.
    
    Validates tool paths and license server connectivity.
    """
    all_profiles = discover_profiles()

    if check_all:
        targets = list(all_profiles.values())
    elif names:
        targets = []
        for name in names:
            profile = all_profiles.get(name)
            if not profile:
                console.print(f"[red]✗ Profile '{name}' not found.[/red]")
                raise SystemExit(1)
            targets.append(profile)
    else:
        # Check loaded profiles
        loaded = get_loaded_profiles()
        if not loaded:
            console.print("[dim]No profiles specified or loaded. Use --all or specify profile names.[/dim]")
            return
        targets = [all_profiles[n] for n in loaded if n in all_profiles]

    has_failure = False

    for profile in targets:
        report = check_profile(profile, timeout)
        _print_check_report(report)
        if not report.passed:
            has_failure = True

    if has_failure:
        raise SystemExit(1)


def _print_check_report(report: ProfileCheckReport) -> None:
    """Pretty-print a health check report."""
    status_icon = "[green]✓[/]" if report.passed else "[red]✗[/]"
    title = f"{status_icon} {report.profile_name} — {report.passed_count}/{report.total} checks passed"

    table = Table(box=box.SIMPLE, show_header=True, border_style="dim")
    table.add_column("Status", width=3, justify="center")
    table.add_column("Category", style="dim", width=12)
    table.add_column("Target")
    table.add_column("Message")

    for result in report.results:
        icon = "[green]✓[/]" if result.passed else (
            "[red]✗[/]" if result.severity == "error" else "[yellow]⚠[/]"
        )
        msg_style = "" if result.passed else (
            "red" if result.severity == "error" else "yellow"
        )
        msg_text = f"[{msg_style}]{result.message}[/]" if msg_style else result.message
        table.add_row(
            icon,
            result.category,
            result.target,
            msg_text,
        )

    console.print(Panel(table, title=title, border_style="green" if report.passed else "red"))
    console.print()


@cli.command("init")
@click.option("--path", "-p", default=".", help="Project root or team profile directory path.")
@click.option("--level", "-l", type=click.Choice(["project", "team"]),
              default="project", help="Initialize project (.ems/profiles) or team profile directory.")
@click.option("--register", is_flag=True,
              help="For --level team, save this path as team_profile_dir in EMS config.")
def init_project(path: str, level: str, register: bool) -> None:
    """Initialize profile directory for a project or team."""
    target_root = Path(path).expanduser().resolve()

    if level == "team":
        ems_dir = target_root
    else:
        ems_dir = target_root / ".ems" / "profiles"

    sample = ems_dir / "example.yaml"
    already_existed = ems_dir.exists() and any(ems_dir.glob("*.y*ml"))
    ems_dir.mkdir(parents=True, exist_ok=True)

    if already_existed:
        console.print(f"[yellow]⚠ Profiles already exist at {ems_dir}[/yellow]")
    else:
        sample.write_text('''# Example EDA Profile
# Rename this file and customize for your EDA tools
name: example_tool
version: "1.0"
description: "Example EDA tool profile"

tools:
  example:
    path: /opt/eda/example/bin
    executable: example

environment:
  EXAMPLE_HOME: /opt/eda/example
  PATH:
    prepend:
      - /opt/eda/example/bin

license:
  type: flexlm
  server: license.example.com
  port: 27000
  env_var: LM_LICENSE_FILE
  value: "27000@license.example.com"

dependencies: []
''')
        if level == "team":
            console.print(f"[green]✓ Initialized team profile directory at {ems_dir}[/green]")
            console.print(f"  [dim]Created sample profile: {sample}[/dim]")
        else:
            console.print(f"[green]✓ Initialized .ems/ at {target_root}[/green]")
            console.print(f"  [dim]Created sample profile: .ems/profiles/example.yaml[/dim]")
            console.print(f"  [dim]Edit the sample or add your own .yaml files.[/dim]")

    if level == "team":
        if register:
            cfg = load_config()
            cfg["team_profile_dir"] = str(ems_dir)
            save_config(cfg)
            console.print(f"[green]✓ Registered team_profile_dir = {ems_dir}[/green]")
        else:
            console.print(
                f"  [dim]Share with team via 'export EMS_TEAM_DIR={ems_dir}' "
                f"or 'ems config --set -k team_profile_dir -v {ems_dir}'[/dim]"
            )


@cli.command("search")
@click.argument("keyword")
def search_profiles(keyword: str) -> None:
    """Search profiles by name or description."""
    profiles = discover_profiles()
    keyword_lower = keyword.lower()

    matches = {
        name: p for name, p in profiles.items()
        if keyword_lower in name.lower() or keyword_lower in (p.description or "").lower()
    }

    if not matches:
        console.print(f"[dim]No profiles matching '{keyword}'.[/dim]")
        return

    table = Table(
        title=f"🔍 Search: '{keyword}'",
        box=box.ROUNDED,
        border_style="dim",
    )
    table.add_column("Name", style="bold")
    table.add_column("Version", style="dim")
    table.add_column("Level")
    table.add_column("Description", style="dim italic")

    for name, profile in sorted(matches.items()):
        level_color = LEVEL_COLORS.get(profile.level, "white")
        table.add_row(
            name,
            profile.version or "-",
            f"[{level_color}]{profile.level}[/]",
            profile.description or "-",
        )

    console.print(table)


@cli.command("shell-init")
@click.argument("shell", type=click.Choice(list(SUPPORTED_SHELLS)))
def shell_init(shell: str) -> None:
    """Output shell initialization script.

    bash/zsh: eval "$(ems shell-init bash)"
    tcsh/csh: eval "`\\ems shell-init tcsh`"
    fish:     ems shell-init fish | source
    """
    print(get_shell_init(shell))


@cli.command(
    "_shell-eval",
    hidden=True,
    add_help_option=False,
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
)
@click.argument("target_shell", type=click.Choice(list(SUPPORTED_SHELLS)))
@click.argument("args", nargs=-1, type=click.UNPROCESSED)
def shell_eval_bridge(target_shell: str, args: tuple[str, ...]) -> None:
    """Internal bridge for csh/tcsh alias evaluation."""
    has_help = "--help" in args or "-h" in args
    has_dry_run = "--dry-run" in args
    is_load_or_unload = bool(args) and args[0] in ("load", "unload")

    forward_args = list(args)
    if is_load_or_unload and not has_help:
        has_explicit_shell = any(
            a in ("--shell", "-s") or a.startswith("--shell=")
            for a in forward_args
        )
        if not has_explicit_shell:
            forward_args.extend(["--shell", target_shell])

    is_eval_cmd = is_load_or_unload and not has_help and not has_dry_run

    orig_stdout = sys.stdout
    try:
        if not is_eval_cmd:
            sys.stdout = sys.stderr
        rv = cli.main(args=forward_args, prog_name="ems", standalone_mode=False)
        if isinstance(rv, int) and rv != 0:
            raise SystemExit(rv)
    except click.ClickException as exc:
        exc.show(file=sys.stderr)
        raise SystemExit(exc.exit_code)
    except click.exceptions.Exit as exc:
        raise SystemExit(exc.exit_code)
    except click.Abort:
        console.print("[red]Aborted![/red]")
        raise SystemExit(1)
    finally:
        sys.stdout = orig_stdout


@cli.command("config")
@click.option("--show", "action", flag_value="show", default=True, help="Show current config.")
@click.option("--set", "action", flag_value="set", help="Set a config value.")
@click.option("--key", "-k", help="Config key.")
@click.option("--value", "-v", "val", help="Config value.")
def config_cmd(action: str, key: str, val: str) -> None:
    """Show or modify EMS configuration."""
    config = load_config()

    if action == "set" and key and val:
        if key == "default_shell" and val not in SUPPORTED_SHELLS:
            console.print(
                f"[red]✗ Invalid shell '{val}'. "
                f"Supported: {', '.join(SUPPORTED_SHELLS)}[/red]"
            )
            raise SystemExit(1)
        config[key] = val
        save_config(config)
        console.print(f"[green]✓ Set {key} = {val}[/green]")
    else:
        console.print(Panel.fit(
            "\n".join(f"[cyan]{k}[/]: {v}" for k, v in config.items()),
            title=f"⚙️  Config ({get_config_path()})",
            border_style="dim",
        ))


@cli.command("create")
@click.argument("name")
@click.option("--level", "-l", type=click.Choice(["team", "project", "user"]),
              default="user", help="Profile level.")
def create_profile(name: str, level: str) -> None:
    """Create a new profile interactively."""
    # Determine target directory
    if level == "project":
        from .manager import _find_project_root
        project_root = _find_project_root()
        if not project_root:
            console.print("[red]✗ No .ems/ directory found. Run 'ems init' first.[/red]")
            raise SystemExit(1)
        target_dir = project_root / ".ems" / "profiles"
    elif level == "team":
        if not has_configured_team_dir():
            console.print(
                "[red]✗ No team profile directory configured. "
                "Set EMS_TEAM_DIR or run 'ems init --level team -p <dir> --register'.[/red]"
            )
            raise SystemExit(1)
        target_dir = get_team_profile_dirs()[-1]
    else:
        target_dir = get_user_profile_dir()

    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / f"{name}.yaml"

    if target_file.exists():
        console.print(f"[red]✗ Profile '{name}' already exists at {target_file}[/red]")
        raise SystemExit(1)

    # Interactive prompts
    version = click.prompt("Version", default="1.0")
    description = click.prompt("Description", default="")
    tool_path = click.prompt("Tool base path", default=f"/opt/eda/{name}")
    executable = click.prompt("Main executable", default=name)
    lic_server = click.prompt("License server (empty to skip)", default="")
    lic_port = click.prompt("License port", default="27000") if lic_server else "27000"

    # Generate YAML
    import yaml
    profile_data = {
        "name": name,
        "version": version,
        "description": description,
        "tools": {
            name: {
                "path": f"{tool_path}/bin",
                "executable": executable,
            }
        },
        "environment": {
            f"{name.upper()}_HOME": tool_path,
            "PATH": {"prepend": [f"{tool_path}/bin"]},
        },
        "dependencies": [],
    }

    if lic_server:
        profile_data["license"] = {
            "type": "flexlm",
            "server": lic_server,
            "port": int(lic_port),
            "env_var": "LM_LICENSE_FILE",
            "value": f"{lic_port}@{lic_server}",
        }

    with open(target_file, 'w') as f:
        yaml.dump(profile_data, f, default_flow_style=False, sort_keys=False)

    console.print(f"[green]✓ Created profile: {target_file}[/green]")


def _print_search_paths() -> None:
    """Print where EMS looks for profiles."""
    tree = Tree("📂 [bold]Profile search paths[/bold]")
    for level, path in get_profile_dirs():
        exists = path.is_dir()
        status = "[green]✓[/]" if exists else "[dim]✗[/]"
        level_color = LEVEL_COLORS.get(level, "white")
        tree.add(f"{status} [{level_color}]{level}[/]: {path}")
    console.print(tree)


if __name__ == "__main__":
    cli()
