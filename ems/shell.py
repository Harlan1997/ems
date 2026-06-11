from __future__ import annotations
"""Shell integration — generates shell init scripts."""

BASH_INIT = r'''
# EMS - EDA Profile Management System
# Add to .bashrc: eval "$(ems shell-init bash)"

ems() {
    local cmd="${1:-}"
    case "$cmd" in
        load|unload)
            local _ems_out
            _ems_out=$(command ems "$@" --shell bash 2>&1)
            local _ems_rc=$?
            if [ $_ems_rc -eq 0 ]; then
                eval "$_ems_out"
            else
                echo "$_ems_out" >&2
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
# Add to .zshrc: eval "$(ems shell-init zsh)"

ems() {
    local cmd="${1:-}"
    case "$cmd" in
        load|unload)
            local _ems_out
            _ems_out=$(command ems "$@" --shell zsh 2>&1)
            local _ems_rc=$?
            if [ $_ems_rc -eq 0 ]; then
                eval "$_ems_out"
            else
                echo "$_ems_out" >&2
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
# Add to config.fish: ems shell-init fish | source

function ems
    set -l cmd $argv[1]
    switch "$cmd"
        case load unload
            set -l _ems_out (command ems $argv --shell fish 2>&1)
            set -l _ems_rc $status
            if test $_ems_rc -eq 0
                eval $_ems_out
            else
                echo $_ems_out >&2
                return $_ems_rc
            end
        case '*'
            command ems $argv
    end
end
'''


def get_shell_init(shell: str) -> str:
    """Get shell initialization script."""
    scripts = {
        "bash": BASH_INIT,
        "zsh": ZSH_INIT,
        "fish": FISH_INIT,
    }
    if shell not in scripts:
        raise ValueError(f"Unsupported shell: {shell}. Supported: {', '.join(scripts.keys())}")
    return scripts[shell].strip()
