# Source this file in Bash or Zsh after activating the virtual environment.
if [ -n "${BASH_VERSION:-}" ]; then
    if [ "${BASH_SOURCE[0]}" = "$0" ]; then
        printf '%s\n' 'Use: source scripts/setup_env.sh --resource-group <name>' >&2
        exit 1
    fi
elif [ -z "${ZSH_VERSION:-}" ]; then
    printf '%s\n' 'This wrapper requires Bash or Zsh and must be sourced.' >&2
    return 1
elif [ "${ZSH_EVAL_CONTEXT##*:}" != file ]; then
    printf '%s\n' 'Use: source scripts/setup_env.sh --resource-group <name>' >&2
    exit 1
fi

_foundry_setup_env() {
    local script_dir python_command exports argument
    if [ -n "${BASH_VERSION:-}" ]; then
        script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || return 1
    else
        script_dir="$(cd -- "$(dirname -- "${(%):-%x}")" && pwd)" || return 1
    fi
    for argument in "$@"; do
        if [ "$argument" = --run ]; then
            printf '%s\n' 'Use create_env.py directly for --run; this wrapper loads the current terminal.' >&2
            return 1
        fi
    done
    if command -v python >/dev/null 2>&1; then
        python_command=python
    else
        python_command=python3
    fi
    "$python_command" "$script_dir/create_env.py" "$@" || return 1
    exports="$("$python_command" "$script_dir/load_env.py" --format shell)" || return 1
    eval "$exports" || return 1
    printf '%s\n' 'Workshop environment loaded into the current terminal.'
}

if _foundry_setup_env "$@"; then
    unset -f _foundry_setup_env
else
    unset -f _foundry_setup_env
    return 1
fi
