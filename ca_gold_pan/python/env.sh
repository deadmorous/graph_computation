# Source this file (bash) to get the ca_gold_pan command of a build in this shell:
#
#   source ca_gold_pan/python/env.sh                  # the newest build under build/
#   source ca_gold_pan/python/env.sh build/release    # a build directory
#   source ca_gold_pan/python/env.sh path/to/launcher # a launcher (build/<dir>/ca_gold_pan/python/ca_gold_pan)
#
# It sets and exports CA_GOLD_PAN_CMD (the launcher's absolute path) and defines and exports
# the shell function ca_gold_pan, so scripts started from this shell can call either: a
# program uses $CA_GOLD_PAN_CMD, a bash script (or `bash -c`) can call ca_gold_pan. The
# newest build is the one whose Python module (_ca_gold_pan*.so) was built last: the launcher
# itself only changes when CMake configures. Source it again after building another tree.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo "error: source this file, don't run it: source ${0} [BUILD_DIR | LAUNCHER]" >&2
    exit 1
fi

_ca_gold_pan_env() {
    local repo here launcher arg module best="" best_module=""
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    repo="$(cd "${here}/../.." && pwd)"

    _ca_gold_pan_module() {  # <launcher>: the module file next to it, if built
        local m
        for m in "$(dirname "$1")"/module/_ca_gold_pan*.so; do
            [[ -f "$m" ]] && { echo "$m"; return 0; }
        done
        return 1
    }

    arg="${1:-}"
    if [[ -n "${arg}" ]]; then
        if [[ -d "${arg}" ]]; then
            launcher="${arg%/}/ca_gold_pan/python/ca_gold_pan"
        else
            launcher="${arg}"
        fi
        if [[ ! -x "${launcher}" ]]; then
            echo "error: no ca_gold_pan launcher at ${launcher}" >&2
            echo "       (configure that build with -DGRAPH_COMPUTATION_BUILD_PYTHON=ON)" >&2
            return 1
        fi
        best="$(cd "$(dirname "${launcher}")" && pwd)/$(basename "${launcher}")"
        best_module="$(_ca_gold_pan_module "${best}")"
    else
        for launcher in "${repo}"/build/*/ca_gold_pan/python/ca_gold_pan; do
            [[ -x "${launcher}" ]] || continue
            module="$(_ca_gold_pan_module "${launcher}")" || continue
            if [[ -z "${best}" || "${module}" -nt "${best_module}" ]]; then
                best="${launcher}"
                best_module="${module}"
            fi
        done
        if [[ -z "${best}" ]]; then
            echo "error: no built ca_gold_pan under ${repo}/build/*/" >&2
            echo "       (build with -DGRAPH_COMPUTATION_BUILD_PYTHON=ON, see CLAUDE.md)" >&2
            return 1
        fi
    fi

    export CA_GOLD_PAN_CMD="${best}"
    # The path is written into the function, so it works without the variable too.
    eval "ca_gold_pan() { $(printf '%q' "${best}") \"\$@\"; }"
    export -f ca_gold_pan

    if [[ -n "${best_module}" ]]; then
        echo "ca_gold_pan: ${best} (module built $(date -r "${best_module}" '+%F %R'))"
    else
        echo "ca_gold_pan: ${best} (warning: its module is not built yet)" >&2
    fi
}

if _ca_gold_pan_env "$@"; then
    unset -f _ca_gold_pan_env _ca_gold_pan_module
else
    unset -f _ca_gold_pan_env _ca_gold_pan_module
    return 1
fi
