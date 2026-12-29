# Package manifest for podlet. Sourced by scripts/package-debian.sh.
# Keeps upstream podlet/podlet untouched while preserving Debian 13 Rust build and Quadlet smoke checks.

# shellcheck disable=SC2034
PKG_NAME='podlet';
# shellcheck disable=SC2034
PKG_SOURCE_DIR='podlet';
# shellcheck disable=SC2034
PKG_ARCHITECTURES=(amd64 arm64);
# shellcheck disable=SC2034
PKG_REQUIRED_FILES=(
  Cargo.toml
  Cargo.lock
);
# shellcheck disable=SC2034
PKG_SOURCE_EXCLUDES=();
# Only request Debian's cargo/rustc APT packages when absent from PATH so an existing rustup toolchain is never conflicted.
# shellcheck disable=SC2034
PKG_BUILD_DEPS=(jq);
if ! command -v cargo >/dev/null 2>&1 || ! command -v rustc >/dev/null 2>&1; then
  PKG_BUILD_DEPS+=(cargo rustc);
fi;
# shellcheck disable=SC2034
PKG_BUILD_TOOLS=(cargo rustc jq);
# shellcheck disable=SC2034
PKG_CACHE_MOUNT_REL='.debian-cargo-home';
# shellcheck disable=SC2034
PKG_LOCKFILES=(Cargo.lock);
# shellcheck disable=SC2034
PKG_PROFILES=();
# shellcheck disable=SC2034
PKG_DEFAULT_PROFILE='';
# shellcheck disable=SC2034
PKG_PROFILE_ENV_VAR='';
# shellcheck disable=SC2034
PKG_DEFAULT_ORIGIN='Podlet';
# shellcheck disable=SC2034
PKG_DEFAULT_LABEL='Podlet';

# Print installation guidance for either Debian's cargo/rustc or rustup when missing from PATH.
pkg_check_missing_tools_hint() {
  local tool;
  local missing_rust=false;
  for tool in "${missing[@]}"; do
    if [[ "$tool" == cargo || "$tool" == rustc ]]; then
      missing_rust=true;
    fi;
  done;
  if [[ "$missing_rust" == true ]]; then
    printf '%s\n' \
      'Install Rust >= 1.85 via Debian packages (sudo apt-get install --no-install-recommends cargo rustc) or a local/rustup toolchain on PATH.' >&2;
  fi;
}

# Verify the native Rust compiler satisfies Podlet's >= 1.85 minimum and matches the host architecture.
pkg_check_toolchain() {
  local required_rust='1.85' rust_target rust_version rust_host;
  case "$architecture" in
    amd64) rust_target=x86_64-unknown-linux-gnu ;;
    arm64) rust_target=aarch64-unknown-linux-gnu ;;
    *) printf 'Unsupported native architecture: %s\n' "$architecture" >&2; exit 1 ;;
  esac;
  rust_version="$(cd -- "$upstream_dir" && rustc --version | awk '{ print $2 }')";
  if [[ -z "$rust_version" ]] || ! dpkg --compare-versions "$rust_version" ge "$required_rust"; then
    printf 'podlet requires rustc >= %s; got %s.\n' "$required_rust" "${rust_version:-unknown}" >&2;
    printf '%s\n' \
      'Use Debian 13 cargo/rustc (1.85.1) or provision a Rust >= 1.85 toolchain via rustup on PATH.' >&2;
    exit 1;
  fi;
  rust_host="$(cd -- "$upstream_dir" && rustc -vV | awk '/^host: / { print $2 }')";
  if [[ "$rust_host" != "$rust_target" ]]; then
    printf 'Expected native Rust compiler %s; got %s.\n' "$rust_target" "$rust_host" >&2;
    exit 1;
  fi;
}

# Populate the isolated Cargo cache before switching to offline dpkg-buildpackage execution.
pkg_prepare_build() {
  local rust_target;
  case "$architecture" in
    amd64) rust_target=x86_64-unknown-linux-gnu ;;
    arm64) rust_target=aarch64-unknown-linux-gnu ;;
    *) printf 'Unsupported native architecture: %s\n' "$architecture" >&2; exit 1 ;;
  esac;
  export CARGO_HOME="$source_dir/.debian-cargo-home";
  if [[ "$skip_fetch" == false ]]; then
    CARGO_NET_OFFLINE=false cargo fetch --locked --target "$rust_target";
  fi;
  export CARGO_NET_OFFLINE=true;
}

# Verify the extracted podlet binary reports the Cargo version and generates a valid Quadlet file.
pkg_smoke_test() {
  local binary_version upstream_version;
  binary_version="$("$extracted_dir/usr/bin/podlet" --version)";
  upstream_version="$(cargo metadata --locked --offline --no-deps --format-version 1 | jq -er '.packages[] | select(.name == "podlet") | .version')";
  if [[ -z "$upstream_version" || "$binary_version" != "podlet $upstream_version" ]]; then
    printf 'Unexpected extracted executable version: %s\n' "$binary_version" >&2;
    exit 1;
  fi;
  "$extracted_dir/usr/bin/podlet" --skip-services-check --podman-version 5.4 \
    podman run quay.io/podman/hello > "$work_dir/smoke.container";
  if ! grep -Fxq '[Container]' "$work_dir/smoke.container" \
    || ! grep -Fxq 'Image=quay.io/podman/hello' "$work_dir/smoke.container"; then
    printf '%s\n' 'The extracted executable did not generate the expected Quadlet.' >&2;
    exit 1;
  fi;
}
