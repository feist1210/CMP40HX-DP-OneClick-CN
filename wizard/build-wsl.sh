#!/usr/bin/env bash
# 只构建，不写 EFI / NVRAM / Windows 注册表。
set -euo pipefail
project="$(cd "${1:?project directory required}" && pwd)"
out="${2:?output path required}"
[[ "$(uname -m)" == x86_64 ]] || { echo "需要 x86_64 WSL"; exit 2; }
for c in git python3 gcc curl sha256sum; do
    command -v "$c" >/dev/null || { echo "WSL 缺少 $c；请先在 Debian/Ubuntu 运行 sudo apt install git python3 build-essential curl ca-certificates"; exit 2; }
done
work="$(mktemp -d "$HOME/cmp40hx-cn-XXXXXXXX")"
echo "隔离构建目录：$work"
export CARGO_HOME="$work/cargo" RUSTUP_HOME="$work/rustup"
export PATH="$CARGO_HOME/bin:$PATH"
curl --fail --location --proto '=https' --tlsv1.2 --silent --show-error https://sh.rustup.rs -o "$work/rustup-init.sh"
sh "$work/rustup-init.sh" -y --no-modify-path --profile minimal --default-toolchain none
rustup toolchain install 1.100.1 --profile minimal --target x86_64-unknown-uefi --component rustfmt --component clippy
bash "$project/efi/build.sh" "$work/build" "$out"
