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
    check_conflicts,
    discover_profiles,
    expand_bundle_unloads,
    find_profile,
    get_loaded_profiles,
    get_profile_dirs,
    get_team_profile_dirs,
    get_user_profile_dir,
    has_configured_team_dir,
    match_loaded_profiles,
    resolve_dependencies,
    resolve_profile,
)
from .environment import (
    generate_load_script,
    generate_switch_script,
    generate_unload_script,
    generate_unuse_script,
    generate_use_script,
)
from .checker import check_profile, ProfileCheckReport, CheckResult
from .shell import EVAL_SUBCOMMANDS, SUPPORTED_SHELLS, get_shell_init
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
    "use": "bright_magenta",
}

LEVEL_ICONS = {
    "system": "🖥️ ",
    "team": "👥",
    "project": "📁",
    "user": "👤",
    "use": "📌",
}


def _count_tool_versions(profiles: dict[str, Profile]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for p in profiles.values():
        counts[p.name] = counts.get(p.name, 0) + 1
    return counts


def _format_profile_tags(profile: Profile, tool_counts: dict[str, int]) -> str:
    tags: list[str] = []
    if profile.bundle:
        tags.append("[magenta]bundle[/]")
    elif profile.default and (profile.versioned_id or tool_counts.get(profile.name, 0) > 1):
        tags.append("[cyan]default[/]")
    return f" ({', '.join(tags)})" if tags else ""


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

    tool_counts = _count_tool_versions(profiles)
    shown_count = 0
    for pid, profile in sorted(profiles.items()):
        if level != "all" and profile.level != level:
            continue
        shown_count += 1

        is_loaded = pid in loaded or (not profile.versioned_id and profile.name in loaded)
        status = "[bold green]●[/]" if is_loaded else "[dim]○[/]"
        level_color = LEVEL_COLORS.get(profile.level, "white")
        level_icon = LEVEL_ICONS.get(profile.level, "")
        level_text = f"{level_icon} [{level_color}]{profile.level}[/]"
        label = f"{pid}{_format_profile_tags(profile, tool_counts)}"

        table.add_row(
            status,
            label,
            profile.version or "-",
            level_text,
            profile.description or "-",
        )

    console.print(table)
    console.print(f"\n  [dim]Showing {shown_count} profile(s). "
                  f"Loaded: {len(loaded)}[/dim]")


@cli.command("avail")
@click.argument("pattern", required=False, default="")
@click.option("--level", "-l", type=click.Choice([*PROFILE_LEVELS, "all"]),
              default="all", help="Filter by profile level.")
def avail_profiles(pattern: str, level: str) -> None:
    """Show available tools, versions, and bundles (like 'module avail')."""
    profiles = discover_profiles()
    loaded = get_loaded_profiles()

    if not profiles:
        console.print("[dim]No profiles available.[/dim]")
        _print_search_paths()
        return

    pat = pattern.lower().strip()
    tool_counts = _count_tool_versions(profiles)

    # Group profiles by (level, base_dir) in search path priority order
    grouped: list[tuple[str, str, list[Profile]]] = []
    seen_ids: set[str] = set()

    for lvl, pdir in get_profile_dirs():
        if level != "all" and lvl != level:
            continue
        if not pdir.is_dir():
            continue
        resolved_pdir = pdir.resolve()
        items: list[Profile] = []
        for pid, prof in sorted(profiles.items()):
            if pid in seen_ids or prof.level != lvl:
                continue
            try:
                src_parent = Path(prof.source_path).resolve()
                if resolved_pdir not in src_parent.parents:
                    continue
            except OSError:
                continue
            if pat and (
                pat not in pid.lower()
                and pat not in prof.name.lower()
                and pat not in (prof.description or "").lower()
            ):
                continue
            items.append(prof)
            seen_ids.add(pid)
        if items:
            grouped.append((lvl, str(pdir), items))

    if not grouped:
        console.print(f"[dim]No profiles matching '{pattern}'.[/dim]")
        return

    total_shown = 0
    for lvl, dir_str, items in grouped:
        lvl_color = LEVEL_COLORS.get(lvl, "white")
        lvl_icon = LEVEL_ICONS.get(lvl, "")
        table = Table(
            box=box.SIMPLE,
            show_header=True,
            border_style="dim",
            expand=True,
        )
        table.add_column("", width=2, justify="center")
        table.add_column("Module / Version", style="bold")
        table.add_column("Flags", width=16)
        table.add_column("Description", style="dim italic")

        for prof in items:
            total_shown += 1
            is_loaded = prof.id in loaded
            mark = "[bold green]●[/]" if is_loaded else "[dim]·[/]"
            flags: list[str] = []
            if is_loaded:
                flags.append("[green]loaded[/]")
            if prof.bundle:
                flags.append("[magenta]bundle[/]")
            elif prof.default and (prof.versioned_id or tool_counts.get(prof.name, 0) > 1):
                flags.append("[cyan]default[/]")

            table.add_row(
                mark,
                prof.id,
                ", ".join(flags) if flags else "-",
                prof.description or "-",
            )

        console.print(Panel(
            table,
            title=f"{lvl_icon} [{lvl_color}]{lvl}[/] — [dim]{dir_str}[/dim]",
            border_style=lvl_color,
            box=box.ROUNDED,
        ))

    console.print(
        f"  [dim]Total: {total_shown} available | Loaded: {len(loaded)} "
        f"(● = loaded, default = selected by bare tool name)[/dim]"
    )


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
    header.append(f"{profile.id}", style="bold bright_white")
    if profile.version and not profile.versioned_id:
        header.append(f" v{profile.version}", style="dim")
    if profile.default:
        header.append("  (default)", style="cyan")
    if profile.bundle:
        header.append("  [bundle]", style="magenta")
    if profile.description:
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
        console.print()

    # Conflicts
    if profile.conflicts:
        tree = Tree("⛔ [bold]Conflicts[/bold]")
        for c in profile.conflicts:
            tree.add(f"[red]{c}[/red]")
        console.print(tree)


@cli.command("load")
@click.argument("names", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell (defaults to config default_shell or bash).")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress informational status messages.")
def load_profiles(names: tuple[str, ...], shell: str | None, dry_run: bool, quiet: bool) -> None:
    """Load one or more profiles (or tool/version, flow/bundle) into the current shell."""
    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()
    to_load: list[Profile] = []

    for spec in names:
        profile = resolve_profile(spec, all_profiles)
        if not profile:
            console.print(f"[red]✗ Profile '{spec}' not found.[/red]")
            raise SystemExit(1)

        if profile.id in loaded:
            if not quiet:
                console.print(f"[yellow]⚠ Profile '{profile.id}' is already loaded.[/yellow]")
            continue

        try:
            deps = resolve_dependencies(profile, all_profiles, loaded_ids=loaded)
            for dep in deps:
                if dep.id not in [p.id for p in to_load] and dep.id not in loaded:
                    to_load.append(dep)
        except ValueError as e:
            console.print(f"[red]✗ {e}[/red]")
            raise SystemExit(1)

    if not to_load:
        return

    conflict_err = check_conflicts(to_load, loaded, all_profiles)
    if conflict_err:
        console.print(f"[red]✗ {conflict_err}[/red]")
        raise SystemExit(1)

    script = generate_load_script(to_load, target_shell)

    if dry_run:
        console.print(Panel(script, title="Dry Run", border_style="yellow"))
    else:
        # Output to stdout for eval
        print(script)
        if not quiet:
            for p in to_load:
                console.print(f"[green]✓ Loaded:[/green] {p.id}")


@cli.command("unload")
@click.argument("names", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell (defaults to config default_shell or bash).")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress informational status messages.")
def unload_profiles(names: tuple[str, ...], shell: str | None, dry_run: bool, quiet: bool) -> None:
    """Unload one or more profiles (by tool name, tool/version, or bundle)."""
    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()
    matched_ids: list[str] = []

    for spec in names:
        hits = match_loaded_profiles(spec, loaded, all_profiles)
        if not hits:
            if not quiet:
                console.print(f"[yellow]⚠ Profile '{spec}' is not loaded.[/yellow]")
            continue
        for hid in hits:
            if hid not in matched_ids:
                matched_ids.append(hid)

    if not matched_ids:
        return

    expanded_ids = expand_bundle_unloads(matched_ids, loaded, all_profiles)
    unloading_set = set(expanded_ids)
    to_unload: list[Profile] = []
    for uid in expanded_ids:
        prof = all_profiles.get(uid) or Profile(
            name=uid.split("/", 1)[0] if "/" in uid else uid,
            version=uid.split("/", 1)[1] if "/" in uid else "",
            versioned_id="/" in uid,
        )
        to_unload.append(prof)

    remaining_profiles = [
        all_profiles[n] for n in loaded
        if n not in unloading_set and n in all_profiles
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
        if not quiet:
            for p in to_unload:
                console.print(f"[red]✗ Unloaded:[/red] {p.id}")


def _run_switch(
    specs: tuple[str, ...],
    shell: str | None,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Shared implementation for 'ems switch' and 'ems swap'."""
    if len(specs) not in (1, 2):
        console.print("[red]✗ Usage: ems switch [OLD_PROFILE] NEW_PROFILE[/red]")
        raise SystemExit(1)

    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()

    new_spec = specs[-1]
    new_profile = resolve_profile(new_spec, all_profiles)
    if not new_profile:
        console.print(f"[red]✗ Profile '{new_spec}' not found.[/red]")
        raise SystemExit(1)

    old_spec = specs[0] if len(specs) == 2 else new_profile.name
    old_hits = match_loaded_profiles(old_spec, loaded, all_profiles)

    if len(specs) == 2 and not old_hits:
        console.print(f"[red]✗ Profile '{old_spec}' is not currently loaded.[/red]")
        raise SystemExit(1)

    if old_hits == [new_profile.id]:
        if not quiet:
            console.print(f"[yellow]⚠ Profile '{new_profile.id}' is already active.[/yellow]")
        return

    unloading_set = set(old_hits)
    to_unload = [
        all_profiles.get(uid) or Profile(
            name=uid.split("/", 1)[0] if "/" in uid else uid,
            version=uid.split("/", 1)[1] if "/" in uid else "",
            versioned_id="/" in uid,
        )
        for uid in old_hits
    ]
    staying_ids = [lid for lid in loaded if lid not in unloading_set]
    remaining_profiles = [all_profiles[n] for n in staying_ids if n in all_profiles]

    try:
        deps = resolve_dependencies(new_profile, all_profiles, loaded_ids=staying_ids)
    except ValueError as e:
        console.print(f"[red]✗ {e}[/red]")
        raise SystemExit(1)

    to_load = [dep for dep in deps if dep.id not in staying_ids]
    conflict_err = check_conflicts(to_load, staying_ids, all_profiles)
    if conflict_err:
        console.print(f"[red]✗ {conflict_err}[/red]")
        raise SystemExit(1)

    script = generate_switch_script(
        to_unload=to_unload,
        to_load=to_load,
        shell=target_shell,
        remaining_profiles=remaining_profiles,
    )
    if dry_run:
        console.print(Panel(script, title="Dry Run (Switch)", border_style="yellow"))
    else:
        print(script)
        if not quiet:
            if to_unload:
                old_label = ", ".join(p.id for p in to_unload)
                console.print(f"[cyan]↻ Switched:[/cyan] {old_label} → {new_profile.id}")
            else:
                for p in to_load:
                    console.print(f"[green]✓ Loaded:[/green] {p.id}")


@cli.command("switch")
@click.argument("specs", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell.")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress informational status messages.")
def switch_profile(specs: tuple[str, ...], shell: str | None, dry_run: bool, quiet: bool) -> None:
    """Switch active tool version (like 'module switch [old] new')."""
    _run_switch(specs, shell, dry_run, quiet)


@cli.command("swap")
@click.argument("specs", nargs=-1, required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell.")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress informational status messages.")
def swap_profile(specs: tuple[str, ...], shell: str | None, dry_run: bool, quiet: bool) -> None:
    """Alias for 'ems switch' (like 'module swap [old] new')."""
    _run_switch(specs, shell, dry_run, quiet)


@cli.command("purge")
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell.")
@click.option("--dry-run", is_flag=True, help="Show what would be done.")
@click.option("--quiet", "-q", is_flag=True, help="Suppress informational status messages.")
def purge_profiles(shell: str | None, dry_run: bool, quiet: bool) -> None:
    """Unload all currently loaded profiles (like 'module purge')."""
    target_shell = _resolve_shell(shell)
    all_profiles = discover_profiles()
    loaded = get_loaded_profiles()
    if not loaded:
        if not quiet:
            console.print("[dim]No profiles currently loaded.[/dim]")
        return

    to_unload: list[Profile] = []
    for uid in reversed(loaded):
        prof = all_profiles.get(uid) or Profile(
            name=uid.split("/", 1)[0] if "/" in uid else uid,
            version=uid.split("/", 1)[1] if "/" in uid else "",
            versioned_id="/" in uid,
        )
        to_unload.append(prof)

    script = generate_unload_script(to_unload, target_shell, remaining_profiles=[])
    if dry_run:
        console.print(Panel(script, title="Dry Run (Purge)", border_style="yellow"))
    else:
        print(script)
        if not quiet:
            console.print(f"[red]✗ Purged {len(to_unload)} profile(s):[/red] {', '.join(p.id for p in to_unload)}")


@cli.command("use")
@click.argument("directory", required=False)
@click.option("--append", "-a", is_flag=True, help="Append instead of prepending to EMS_PATH.")
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell.")
def use_path(directory: str | None, append: bool, shell: str | None) -> None:
    """Add a directory to EMS_PATH in current shell (like 'module use <dir>')."""
    if not directory:
        _print_search_paths()
        return

    target_dir = Path(directory).expanduser().resolve()
    if not target_dir.is_dir():
        console.print(f"[red]✗ Directory not found: {target_dir}[/red]")
        raise SystemExit(1)

    target_shell = _resolve_shell(shell)
    print(generate_use_script(str(target_dir), target_shell, append=append))
    console.print(f"[green]✓ Using profile path:[/green] {target_dir}")


@cli.command("unuse")
@click.argument("directory", required=True)
@click.option("--shell", "-s", type=click.Choice(list(SUPPORTED_SHELLS)),
              default=None, help="Target shell.")
def unuse_path(directory: str, shell: str | None) -> None:
    """Remove a directory from EMS_PATH in current shell (like 'module unuse <dir>')."""
    target_dir = Path(directory).expanduser().resolve()
    target_shell = _resolve_shell(shell)
    print(generate_unuse_script(str(target_dir), target_shell))
    console.print(f"[yellow]✗ Unused profile path:[/yellow] {target_dir}")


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

    for i, pid in enumerate(loaded, 1):
        profile = all_profiles.get(pid) or resolve_profile(pid, all_profiles)
        if profile:
            level_color = LEVEL_COLORS.get(profile.level, "white")
            label = f"{pid} [magenta](bundle)[/]" if profile.bundle else pid
            table.add_row(
                str(i),
                label,
                profile.version or "-",
                f"[{level_color}]{profile.level}[/]",
                profile.description or "-",
            )
        else:
            table.add_row(str(i), pid, "-", "[red]unknown[/]", "Profile definition not found")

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
        for spec in names:
            profile = resolve_profile(spec, all_profiles)
            if not profile:
                console.print(f"[red]✗ Profile '{spec}' not found.[/red]")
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
        report.profile_name = profile.id
        # For bundle profiles without local tools/licenses, verify all dependencies resolve
        if profile.bundle and report.total == 0:
            for dep_spec in profile.dependencies:
                dep = resolve_profile(dep_spec, all_profiles)
                report.results.append(CheckResult(
                    category="dependency",
                    target=dep_spec,
                    passed=dep is not None,
                    message=f"Resolved to {dep.id}" if dep else f"Missing dependency: {dep_spec}",
                ))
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
    is_env_cmd = bool(args) and args[0] in EVAL_SUBCOMMANDS

    forward_args = list(args)
    if is_env_cmd and not has_help:
        has_explicit_shell = any(
            a in ("--shell", "-s") or a.startswith("--shell=")
            for a in forward_args
        )
        if not has_explicit_shell:
            forward_args.extend(["--shell", target_shell])

    is_eval_cmd = is_env_cmd and not has_help and not has_dry_run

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

    if "/" in name:
        tool_part, ver_part = name.split("/", 1)
        target_dir = target_dir / tool_part
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / f"{ver_part}.yaml"
        default_ver = ver_part
        tool_base_name = tool_part
    else:
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / f"{name}.yaml"
        default_ver = "1.0"
        tool_base_name = name

    if target_file.exists():
        console.print(f"[red]✗ Profile '{name}' already exists at {target_file}[/red]")
        raise SystemExit(1)

    # Interactive prompts
    version = click.prompt("Version", default=default_ver)
    description = click.prompt("Description", default="")
    tool_path = click.prompt("Tool base path", default=f"/opt/eda/{tool_base_name}/{version}")
    executable = click.prompt("Main executable", default=tool_base_name)
    lic_server = click.prompt("License server (empty to skip)", default="")
    lic_port = click.prompt("License port", default="27000") if lic_server else "27000"

    # Generate YAML
    import yaml
    profile_data = {
        "name": tool_base_name,
        "version": version,
        "description": description,
        "tools": {
            tool_base_name: {
                "path": f"{tool_path}/bin",
                "executable": executable,
            }
        },
        "environment": {
            f"{tool_base_name.upper()}_HOME": tool_path,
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
