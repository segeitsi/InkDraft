#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
trap 'echo "Не удалось запустить Рукописю. Проверьте сообщение выше."; read -r -p "Нажмите Enter, чтобы закрыть окно." || true' ERR

if ! .venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 12)' 2>/dev/null; then
    echo "Подготавливаю Python 3.12…"
    if command -v python3.12 >/dev/null; then
        python3.12 -m venv .venv
    else
        mkdir -p .runtime
        arch="$(uname -m)"
        if [ "$arch" = "arm64" ]; then arch=aarch64; fi
        target="uv-$arch-apple-darwin"
        if [ ! -x ".runtime/$target/uv" ]; then
            curl -fL --retry 3 "https://github.com/astral-sh/uv/releases/download/0.8.22/$target.tar.gz" -o .runtime/uv.tar.gz
            tar -xzf .runtime/uv.tar.gz -C .runtime
        fi
        export UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python"
        ".runtime/$target/uv" python install 3.12
        python_bin="$(".runtime/$target/uv" python find --managed-python 3.12)"
        "$python_bin" -m venv .venv
    fi
fi

stamp=".venv/rukopisya-requirements.txt"
if ! cmp -s requirements.txt "$stamp" || ! .venv/bin/python -c 'import cv2, onnxruntime, rapidocr_onnxruntime, PySide6.QtWidgets, PIL, matplotlib' 2>/dev/null; then
    echo "Устанавливаю зависимости в папку программы…"
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
    cp requirements.txt "$stamp"
fi
export MPLBACKEND=Agg
exec .venv/bin/python gui.py
