#!/usr/bin/env bash
# 仅构建；独立工作目录，永不挂载活动 ESP 或写入 NVRAM。
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
upstream=5ab796e08126ba4f30eb9b6f5e77d4319f6a1f0c
toolchain=1.100.1
if [[ $# != 2 ]]; then echo "用法: bash efi/build.sh <不存在的构建目录> <不存在的输出目录>"; exit 2; fi
[[ "$(uname -m)" == x86_64 ]] || { echo "需要 x86_64 Linux / WSL"; exit 2; }
for c in git python3 rustup cargo gcc sha256sum; do command -v "$c" >/dev/null || { echo "缺少 $c"; exit 2; }; done
rustup run "$toolchain" rustc --version
[[ ! -e "$1" && ! -e "$2" ]] || { echo "请指定两个不存在的独立目录，拒绝覆盖"; exit 2; }
mkdir -p -- "$1"
work="$(cd "$1" && pwd)"
mkdir -p -- "$2"
out="$(cd "$2" && pwd)"
repo="$work/cmpunlocker"
git init -q "$repo"
git -C "$repo" remote add origin https://github.com/Cyridd/cmpunlocker.git
git -C "$repo" fetch --depth=1 origin "$upstream"
git -C "$repo" checkout --detach FETCH_HEAD
[[ "$(git -C "$repo" rev-parse HEAD)" == "$upstream" ]] || { echo "提交校验失败"; exit 2; }
git -C "$repo" apply --check "$here/patches/0001-merge-display-7gate-on-devid.patch"
git -C "$repo" apply "$here/patches/0001-merge-display-7gate-on-devid.patch"
python3 "$here/verify_port.py" "$repo"
python3 "$here/fix_clippy.py" "$repo/windows/efi-rust/core/src/gen3.rs" "$work/gen3.rs.pre-clippy-fix"
python3 "$here/verify_port.py" "$repo"
git -C "$repo" diff --check
cd "$repo/windows/efi-rust"
export RUSTUP_TOOLCHAIN="$toolchain"
cargo fetch --locked
cargo fetch --locked --target x86_64-unknown-uefi
cargo fmt --all
cargo test --locked --offline -p cmp40-efi-core
cargo clippy --locked --offline -p cmp40-efi-core --all-targets -- -D warnings
python3 tests/test_assets.py
bash build_installer_efi.sh
src=target/x86_64-unknown-uefi/release/cmp40-unlock-full.efi
[[ -s "$src" ]] || { echo "未生成 EFI"; exit 2; }
cp -- "$src" "$out/40HX-DP-DEVID-UNTESTED.efi"
(cd "$out" && sha256sum 40HX-DP-DEVID-UNTESTED.efi > candidate.sha256)
echo "构建完成：$out。新构建候选未在你的硬件上验证；未安装/未重启。"
