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

if [[ ! -x "${venv_dir}/bin/python" ]]; then
    echo "Creating ${venv_dir} with $(${python} --version)"
    "${python}" -m venv "${venv_dir}"
fi

"${venv_dir}/bin/python" -m pip install --upgrade pip
"${venv_dir}/bin/python" -m pip install -r "${script_dir}/requirements.txt"
echo "Python environment ready: ${venv_dir}/bin/python"
