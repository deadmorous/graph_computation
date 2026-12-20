#!/usr/bin/env bash
# Creates (if missing) and updates the Python virtual environment of ca_gold_pan.
#
# Usage: ca_gold_pan/python/setup_venv.sh [<venv_dir>]
#   <venv_dir>  default: .venv in the repository root
#
# The interpreter for a new venv is $PYTHON, else `python3` on PATH (Python 3.12 or newer).
# Then configure CMake with
#   -DGRAPH_COMPUTATION_BUILD_PYTHON=ON -DPython_EXECUTABLE=<venv_dir>/bin/python
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"
venv_dir="${1:-${repo_root}/.venv}"
python="${PYTHON:-python3}"

min_python="3.12"
check_python() {  # <interpreter> <what>
    if ! "$1" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
        echo "error: $2 is $("$1" --version 2>&1), but ca_gold_pan needs Python ${min_python} or newer" >&2
        echo "       (the pinned requirements, e.g. numpy, need it)." >&2
        return 1
    fi
}

if [[ -x "${venv_dir}/bin/python" ]]; then
    check_python "${venv_dir}/bin/python" "the existing venv ${venv_dir}" || {
        echo "       Remove it and run again with PYTHON=<python ${min_python}+>, e.g." >&2
        echo "       rm -rf '${venv_dir}' && PYTHON=python3.12 $0 ${1:-}" >&2
        exit 1
    }
else
    check_python "${python}" "${python}" || {
        echo "       Run again with PYTHON=<python ${min_python}+>, e.g. PYTHON=python3.12 $0 ${1:-}" >&2
        exit 1
    }
    echo "Creating ${venv_dir} with $(${python} --version)"
    "${python}" -m venv "${venv_dir}"
fi

"${venv_dir}/bin/python" -m pip install --upgrade pip
"${venv_dir}/bin/python" -m pip install -r "${script_dir}/requirements.txt"
echo "Python environment ready: ${venv_dir}/bin/python"
