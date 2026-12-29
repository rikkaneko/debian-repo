# Package manifest for pnpm. Sourced by scripts/package-debian.sh.
# Keeps upstream pnpm/pnpm untouched while enforcing pnpm's pinned Rust toolchain and offline build.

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
);
# shellcheck disable=SC2034
PKG_SOURCE_EXCLUDES=(
  ./podlet
  node_modules
  ./.pnpm
);
# Debian 13's rustc/cargo packages (1.85.1) are intentionally omitted because pnpm requires rust-toolchain.toml.
# shellcheck disable=SC2034
PKG_BUILD_DEPS=(cmake pkg-config git);
# shellcheck disable=SC2034
PKG_BUILD_TOOLS=(cargo rustc cmake pkg-config git);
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
