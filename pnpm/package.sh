# Package manifest for pnpm. Sourced by scripts/package-debian.sh.
# Keeps upstream pnpm/pnpm untouched while preserving pnpm's pinned Rust toolchain and smoke checks.

# shellcheck disable=SC2034
PKG_NAME='pnpm';
# shellcheck disable=SC2034
PKG_SOURCE_DIR='pnpm';
# shellcheck disable=SC2034
PKG_ARCHITECTURES=(amd64 arm64);
# shellcheck disable=SC2034
PKG_REQUIRED_FILES=(
  Cargo.toml
  Cargo.lock
  rust-toolchain.toml
  pnpm/npm/pnpm/package.json
  pnpm/crates/config/src/defaults.rs
);
# shellcheck disable=SC2034
PKG_SOURCE_EXCLUDES=(
  ./podlet
  node_modules
  ./.pnpm
);
# Debian 13's rustc/cargo packages (1.85.1) are intentionally omitted because pnpm requires rust-toolchain.toml.
# shellcheck disable=SC2034
PKG_BUILD_DEPS=(cmake pkg-config git jq);
# shellcheck disable=SC2034
PKG_BUILD_TOOLS=(cargo rustc cmake pkg-config git jq);
# shellcheck disable=SC2034
PKG_CACHE_MOUNT_REL='.debian-cargo-home';
# shellcheck disable=SC2034
PKG_LOCKFILES=(Cargo.lock);
# shellcheck disable=SC2034
PKG_PROFILES=(release release-debug);
# shellcheck disable=SC2034
PKG_DEFAULT_PROFILE='release';
# shellcheck disable=SC2034
PKG_PROFILE_ENV_VAR='PNPM_CARGO_PROFILE';
# shellcheck disable=SC2034
PKG_DEFAULT_ORIGIN='pnpm';
# shellcheck disable=SC2034
PKG_DEFAULT_LABEL='pnpm';

# Print rustup provisioning guidance when cargo or rustc is missing from PATH.
pkg_check_missing_tools_hint() {
  local tool;
  local missing_rust=false;
  for tool in "${missing[@]}"; do
    if [[ "$tool" == cargo || "$tool" == rustc ]]; then
      missing_rust=true;
    fi;
  done;
  if [[ "$missing_rust" == true ]]; then
    local required_rust;
    required_rust="$(awk -F'"' '/^[[:space:]]*channel[[:space:]]*=/ { print $2; exit }' "$upstream_dir/rust-toolchain.toml")";
    if [[ -n "$required_rust" ]]; then
      printf 'Install Rust %s via Debian rustup: sudo apt-get install --no-install-recommends rustup; rustup toolchain install %s\n' \
        "$required_rust" "$required_rust" >&2;
    fi;
  fi;
}

# Verify the native Rust toolchain satisfies rust-toolchain.toml inside upstream_dir.
pkg_check_toolchain() {
  local required_rust rust_target rust_version rust_host;
  required_rust="$(awk -F'"' '/^[[:space:]]*channel[[:space:]]*=/ { print $2; exit }' "$upstream_dir/rust-toolchain.toml")";
  if [[ -z "$required_rust" ]]; then
    printf '%s\n' 'Could not read Rust toolchain channel from rust-toolchain.toml.' >&2;
    exit 1;
  fi;
  case "$architecture" in
    amd64) rust_target=x86_64-unknown-linux-gnu ;;
    arm64) rust_target=aarch64-unknown-linux-gnu ;;
    *) printf 'Unsupported native architecture: %s\n' "$architecture" >&2; exit 1 ;;
  esac;
  # Query rustc inside upstream_dir so rustup honors rust-toolchain.toml regardless of caller cwd.
  rust_version="$(cd -- "$upstream_dir" && rustc --version | awk '{ print $2 }')";
  if [[ -z "$rust_version" ]] || ! dpkg --compare-versions "$rust_version" ge "$required_rust"; then
    printf 'pnpm requires rustc >= %s (from rust-toolchain.toml); got %s.\n' "$required_rust" "${rust_version:-unknown}" >&2;
    printf 'Install via Debian rustup: sudo apt-get install --no-install-recommends rustup; rustup toolchain install %s\n' "$required_rust" >&2;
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
  export PNPM_CARGO_PROFILE="$profile";
  if [[ "$skip_fetch" == false ]]; then
    CARGO_NET_OFFLINE=false cargo fetch --locked --target "$rust_target";
  fi;
  export CARGO_NET_OFFLINE=true;
}

# Verify version alignment and offline CLI behavior on the extracted binary outside the checkout.
pkg_smoke_test() {
  local upstream_version binary_version;
  upstream_version="$(jq -er '.version' "$source_dir/pnpm/npm/pnpm/package.json")";
  if [[ -z "$upstream_version" ]] \
    || ! grep -Fq "PNPM_VERSION: &str = \"$upstream_version\"" "$source_dir/pnpm/crates/config/src/defaults.rs"; then
    printf 'Upstream pnpm version mismatch between package.json and defaults.rs: %s\n' "${upstream_version:-empty}" >&2;
    exit 1;
  fi;
  # Run extracted binary checks outside the checkout so root package.json's packageManager pin cannot redirect it.
  mkdir -p -- "$work_dir/smoke/home" "$work_dir/smoke/config" "$work_dir/smoke/cache" \
    "$work_dir/smoke/data" "$work_dir/smoke/state" "$work_dir/smoke/project";
  binary_version="$(cd -- "$work_dir/smoke/project" && env \
    HOME="$work_dir/smoke/home" \
    XDG_CONFIG_HOME="$work_dir/smoke/config" \
    XDG_CACHE_HOME="$work_dir/smoke/cache" \
    XDG_DATA_HOME="$work_dir/smoke/data" \
    XDG_STATE_HOME="$work_dir/smoke/state" \
    PNPM_CONFIG_MANAGE_PACKAGE_MANAGER_VERSIONS=false \
    PNPM_CONFIG_UPDATE_NOTIFIER=false \
    "$extracted_dir/usr/bin/pnpm" --version)";
  if [[ "$binary_version" != "$upstream_version" ]]; then
    printf 'Unexpected extracted executable version: expected %s, got %s\n' "$upstream_version" "$binary_version" >&2;
    exit 1;
  fi;
  (
    cd -- "$work_dir/smoke/project";
    env \
      HOME="$work_dir/smoke/home" \
      XDG_CONFIG_HOME="$work_dir/smoke/config" \
      XDG_CACHE_HOME="$work_dir/smoke/cache" \
      XDG_DATA_HOME="$work_dir/smoke/data" \
      XDG_STATE_HOME="$work_dir/smoke/state" \
      PNPM_CONFIG_MANAGE_PACKAGE_MANAGER_VERSIONS=false \
      PNPM_CONFIG_UPDATE_NOTIFIER=false \
      "$extracted_dir/usr/bin/pnpm" --help > "$work_dir/smoke/help.txt";
    env \
      HOME="$work_dir/smoke/home" \
      XDG_CONFIG_HOME="$work_dir/smoke/config" \
      XDG_CACHE_HOME="$work_dir/smoke/cache" \
      XDG_DATA_HOME="$work_dir/smoke/data" \
      XDG_STATE_HOME="$work_dir/smoke/state" \
      PNPM_CONFIG_MANAGE_PACKAGE_MANAGER_VERSIONS=false \
      PNPM_CONFIG_UPDATE_NOTIFIER=false \
      "$extracted_dir/usr/bin/pnpm" init --bare --no-init-package-manager > "$work_dir/smoke/init.txt";
  );
  if ! grep -Fq 'Usage:' "$work_dir/smoke/help.txt" \
    || [[ ! -s "$work_dir/smoke/project/package.json" ]]; then
    printf '%s\n' 'The extracted pnpm executable did not pass offline CLI smoke checks.' >&2;
    exit 1;
  fi;
}
