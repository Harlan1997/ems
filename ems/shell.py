from __future__ import annotations
"""Shell integration — generates shell init scripts."""

SUPPORTED_SHELLS = ("bash", "zsh", "fish", "tcsh", "csh")
EVAL_SUBCOMMANDS = ("load", "unload", "switch", "swap", "purge", "use", "unuse")

BASH_INIT = r'''
# EMS - EDA Profile Management System
# Add to ~/.bashrc: eval "$(ems shell-init bash)"

ems() {
    local cmd="${1:-}"
    case "$cmd" in
        load|unload|switch|swap|purge|use|unuse)
            case " $* " in
                *" --help "*|*" -h "*)
                    command ems "$@"
                    return $?
                    ;;
                *" --dry-run "*)
                    case " $* " in
                        *" --shell "*|*" -s "*|*" --shell="*)
                            command ems "$@"
                            ;;
                        *)
                            command ems "$@" --shell bash
                            ;;
                    esac
                    return $?
                    ;;
            esac
            local _ems_out
            case " $* " in
                *" --shell "*|*" -s "*|*" --shell="*)
                    _ems_out=$(command ems "$@")
                    ;;
                *)
                    _ems_out=$(command ems "$@" --shell bash)
                    ;;
            esac
            local _ems_rc=$?
            if [ $_ems_rc -eq 0 ]; then
                eval "$_ems_out"
            else
                return $_ems_rc
            fi
            ;;
        *)
            command ems "$@"
            ;;
    esac
}
'''

ZSH_INIT = r'''
# EMS - EDA Profile Management System
# Add to ~/.zshrc: eval "$(ems shell-init zsh)"

ems() {
    local cmd="${1:-}"
    case "$cmd" in
        load|unload|switch|swap|purge|use|unuse)
            case " $* " in
                *" --help "*|*" -h "*)
                    command ems "$@"
                    return $?
                    ;;
                *" --dry-run "*)
                    case " $* " in
                        *" --shell "*|*" -s "*|*" --shell="*)
                            command ems "$@"
                            ;;
                        *)
                            command ems "$@" --shell zsh
                            ;;
                    esac
                    return $?
                    ;;
            esac
            local _ems_out
            case " $* " in
                *" --shell "*|*" -s "*|*" --shell="*)
                    _ems_out=$(command ems "$@")
                    ;;
                *)
                    _ems_out=$(command ems "$@" --shell zsh)
                    ;;
            esac
            local _ems_rc=$?
            if [ $_ems_rc -eq 0 ]; then
                eval "$_ems_out"
            else
                return $_ems_rc
            fi
            ;;
        *)
            command ems "$@"
            ;;
    esac
}
'''

FISH_INIT = r'''
# EMS - EDA Profile Management System
# Add to ~/.config/fish/config.fish: ems shell-init fish | source

function ems
    set -l cmd $argv[1]
    switch "$cmd"
        case load unload switch swap purge use unuse
            if contains -- --help $argv; or contains -- -h $argv
                command ems $argv
                return $status
            end
            if contains -- --dry-run $argv
                if contains -- --shell $argv; or contains -- -s $argv
                    command ems $argv
                else
                    command ems $argv --shell fish
                end
                return $status
            end
            set -l _ems_out
            if contains -- --shell $argv; or contains -- -s $argv
                set _ems_out (command ems $argv)
            else
                set _ems_out (command ems $argv --shell fish)
            end
            set -l _ems_rc $status
            if test $_ems_rc -eq 0
                printf '%s\n' $_ems_out | source
            else
                return $_ems_rc
            end
        case '*'
            command ems $argv
    end
end
'''

# Note: No '#' comment lines in TCSH_INIT because tcsh `eval "`\ems shell-init tcsh`"`
# collapses newlines inside double-quoted backticks into spaces.
TCSH_INIT = (
    "if ( $?histchars ) alias ems "
    "'set _ems_hc = $histchars:q; unset histchars; "
    'set _ems_out = "`\\ems _shell-eval tcsh \\!*:q`"; '
    "set _ems_rc = $status; "
    'if ( $_ems_rc == 0 ) eval "$_ems_out:q"; '
    "set histchars = $_ems_hc:q; unset _ems_hc _ems_out; "
    "test 0 = $_ems_rc' ;\n"
    "if ( ! $?histchars ) alias ems "
    '\'set _ems_out = "`\\ems _shell-eval tcsh \\!*:q`"; '
    "set _ems_rc = $status; "
    'if ( $_ems_rc == 0 ) eval "$_ems_out:q"; '
    "unset _ems_out; "
    "test 0 = $_ems_rc' ;"
)


def normalize_shell(shell: str) -> str:
    """Validate and normalize a shell name (maps 'csh' to 'tcsh')."""
    if shell not in SUPPORTED_SHELLS:
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: {', '.join(SUPPORTED_SHELLS)}"
        )
    return "tcsh" if shell == "csh" else shell


def get_shell_init(shell: str) -> str:
    """Get shell initialization script."""
    scripts = {
        "bash": BASH_INIT,
        "zsh": ZSH_INIT,
        "fish": FISH_INIT,
        "tcsh": TCSH_INIT,
        "csh": TCSH_INIT,
    }
    if shell not in scripts:
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: {', '.join(scripts.keys())}"
        )
    return scripts[shell].strip()
