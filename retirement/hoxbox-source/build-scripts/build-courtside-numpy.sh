#!/bin/bash
set -euo pipefail
cd /home/lyonsjx/apps/courtside
builddeps=/home/lyonsjx/.local/lib/courtside-build-deps
export PATH="$PWD/.venv/bin:$PATH"
export CFLAGS="-I$builddeps/usr/include -I$builddeps/usr/include/python3.12 -I$builddeps/usr/include/x86_64-linux-gnu/python3.12"
export CXXFLAGS="$CFLAGS"
export LD_LIBRARY_PATH="$builddeps/usr/lib/x86_64-linux-gnu/openblas-pthread:${LD_LIBRARY_PATH:-}"
export PKG_CONFIG_PATH="$builddeps/usr/lib/x86_64-linux-gnu/pkgconfig:$builddeps/usr/lib/x86_64-linux-gnu/openblas-pthread/pkgconfig"
find "$builddeps" -name '*.pc' -exec sed -i "s|/usr/|$builddeps/usr/|g; s|^prefix=/usr$|prefix=$builddeps/usr|" {} +
mkdir -p /home/lyonsjx/.cache/courtside-wheels
python -m pip wheel --no-build-isolation --no-deps /home/lyonsjx/.cache/courtside-numpy-unpacked/numpy-2.5.4 -w /home/lyonsjx/.cache/courtside-wheels -Csetup-args=-Dcpu-baseline=none -Csetup-args=-Dcpu-dispatch=none -Ccompile-args=-j2 -Cbuild-dir=/home/lyonsjx/.cache/courtside-numpy-build-tree-02
python -m pip install --no-deps --force-reinstall /home/lyonsjx/.cache/courtside-wheels/numpy-2.5.4-*.whl
python -c 'import numpy;print(numpy.__version__);print(numpy.linalg.solve(numpy.eye(2),numpy.ones(2)))'
