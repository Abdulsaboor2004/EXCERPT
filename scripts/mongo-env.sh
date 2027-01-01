#!/usr/bin/env bash
# Source this file from the repository root. No credentials go into command history.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    echo 'Run source scripts/mongo-env.sh in Bash.' >&2
    exit 2
fi

excerpt_mongo_environment() {
    local value file="${XDG_CONFIG_HOME:-$HOME/.config}/excerpt/mongodb-uri"
    if [[ $- == *x* ]]; then
        echo 'Disable shell tracing with set +x before loading a credential.' >&2
        return 1
    fi
    case "${1:-}" in
        --load)
            [[ -f $file && ! -L $file && -O $file && $(stat -c %a "$file") == 600 ]] || {
                echo 'No private URI file available. Use source scripts/mongo-env.sh --save first.' >&2
                return 1
            }
            IFS= read -r value <"$file" || return 1
            ;;
        --save|'')
            IFS= read -rs -p 'MongoDB URI (hidden): ' value || return 1
            printf '\n'
            ;;
        *) echo 'Use --save, --load or no argument.' >&2; return 2 ;;
    esac
    EXCERPT_MONGODB_URI="$value" .venv/bin/python -m excerpt.mongo_check || return 1
    if [[ ${1:-} == --save ]]; then
        (
            umask 077
            mkdir -p -- "${file%/*}" || exit 1
            tmp=$(mktemp "${file}.XXXXXXXX") || exit 1
            printf '%s\n' "$value" >"$tmp" && mv -fT -- "$tmp" "$file"
        ) || return 1
    fi
    export EXCERPT_MONGODB_URI="$value"
}
if excerpt_mongo_environment "$@"; then
    unset -f excerpt_mongo_environment
    return 0
else
    unset -f excerpt_mongo_environment
    return 1
fi
