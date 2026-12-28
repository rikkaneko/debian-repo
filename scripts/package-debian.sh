#!/usr/bin/env bash
set -euo pipefail;

package="${DEBREPO_PACKAGE:-}";
action="${DEBREPO_ACTION:-all}";
username="${DEBREPO_USERNAME:-${DEBFULLNAME:-}}";
email="${DEBREPO_EMAIL:-${DEBEMAIL:-}}";
signing_key="${DEBREPO_GPG_SIGN_KEY:-${DEB_SIGN_KEYID:-}}";
override_signing_key="${DEBREPO_OVERRIDE_SIGNING_KEY:-false}";
version="${DEBREPO_VERSION:-}";
output_dir="${DEBREPO_OUTPUT_DIR:-}";
repo_dir="${DEBREPO_REPO_DIR:-}";
cache_dir="${DEBREPO_CACHE_DIR:-}";
origin="${DEBREPO_ORIGIN:-}";
label="${DEBREPO_LABEL:-}";
amd64_package="${DEBREPO_AMD64_PACKAGE:-}";
arm64_package="${DEBREPO_ARM64_PACKAGE:-}";
all_package="${DEBREPO_ALL_PACKAGE:-}";
jobs="${DEBREPO_JOBS:-}";
march="${DEBREPO_MARCH:-}";
profile="${DEBREPO_PROFILE:-}";
install_deps="${DEBREPO_INSTALL_DEPS:-false}";
skip_fetch="${DEBREPO_SKIP_FETCH:-false}";
no_sign_build="${DEBREPO_NO_SIGN_BUILD:-false}";
ci="${DEBREPO_CI:-${CI:-false}}";

while (($#)); do
  case "$1" in
    --help|-h)
      printf '%s\n' \
        'Usage: package-debian.sh --package NAME [--action build|repo|all] [OPTIONS]' \
        'Native Debian 13 amd64/arm64 only. CLI arguments override environment values.' \
        '' \
        '  --package NAME           DEBREPO_PACKAGE; managed package directory under repo root' \
        '  --username NAME          DEBREPO_USERNAME (or DEBFULLNAME); maintainer full name' \
        '  --email ADDRESS          DEBREPO_EMAIL (or DEBEMAIL); maintainer email' \
        '  --gpg-sign-key FPR       DEBREPO_GPG_SIGN_KEY (or DEB_SIGN_KEYID); full primary fingerprint' \
        '  --override-signing-key   DEBREPO_OVERRIDE_SIGNING_KEY; rotate SignWith on repo import' \
        '  --action ACTION          DEBREPO_ACTION; build, repo, or all (default: all)' \
        '  --version VERSION        DEBREPO_VERSION; build defaults to <pkg>/debian/changelog' \
        '  --output-dir DIR         DEBREPO_OUTPUT_DIR; default: REPO_ROOT/dist/<pkg>' \
        '  --repo-dir DIR           DEBREPO_REPO_DIR; default: REPO_ROOT/dist/apt' \
        '  --cache-dir DIR          DEBREPO_CACHE_DIR; default: REPO_ROOT/.cache/<pkg>' \
        '  --origin TEXT            DEBREPO_ORIGIN; new repository Origin (default: package or Debian Packages)' \
        '  --label TEXT             DEBREPO_LABEL; new repository Label (default: package or Debian Packages)' \
        '  --amd64-package FILE     DEBREPO_AMD64_PACKAGE; existing amd64 main package' \
        '  --arm64-package FILE     DEBREPO_ARM64_PACKAGE; existing arm64 main package' \
        '  --all-package FILE       DEBREPO_ALL_PACKAGE; existing Architecture: all main package' \
        '  --jobs NUMBER            DEBREPO_JOBS; default: processor count' \
        '  --march TARGET           DEBREPO_MARCH; target microarch (default: x86-64-v3 on amd64, armv8.2-a+crypto on arm64; baseline resets)' \
        '  --profile PROFILE        DEBREPO_PROFILE; package-defined build profile (if supported)' \
        '  --install-deps           DEBREPO_INSTALL_DEPS; permit apt-get installation of build/repo packages' \
        '  --skip-fetch             DEBREPO_SKIP_FETCH; reuse existing prefetch cache without network fetch' \
        '  --no-sign-build          DEBREPO_NO_SIGN_BUILD; repository is still signed' \
        '  --ci                     DEBREPO_CI (or CI); require an already usable signing agent' \
        '' \
        'Boolean environment values: true/false or 1/0. GNUPGHOME selects the existing keyring.' \
        'Names and email are required for build/all. A signing key is required except for unsigned build-only.' \
        'Repo-only requires at least one --amd64-package, --arm64-package, or --all-package.' \
        'Upstream submodules are never modified; <pkg>/debian/ is overlaid inside a temporary build copy.' \
        'Relative paths resolve from the calling directory. No deployment or client configuration is performed.' \
        '' \
        'Example: package-debian.sh --package pnpm --username "Your Name" --email you@example.com --gpg-sign-key FINGERPRINT' \
        'Example: package-debian.sh --package podlet --action build --username "Your Name" --email you@example.com --no-sign-build';
      exit 0;
      ;;
    --install-deps) install_deps=true; shift ;;
    --skip-fetch) skip_fetch=true; shift ;;
    --no-sign-build) no_sign_build=true; shift ;;
    --override-signing-key) override_signing_key=true; shift ;;
    --ci) ci=true; shift ;;
    --package|--action|--username|--email|--gpg-sign-key|--version|--output-dir|--repo-dir|--cache-dir|--origin|--label|--amd64-package|--arm64-package|--all-package|--jobs|--march|--profile)
      if (($# < 2)) || [[ -z "$2" || "$2" == --* ]]; then
        printf 'Missing value for %s\n' "$1" >&2;
        exit 1;
      fi;
      case "$1" in
        --package) package="$2" ;;
        --action) action="$2" ;;
        --username) username="$2" ;;
        --email) email="$2" ;;
        --gpg-sign-key) signing_key="$2" ;;
        --version) version="$2" ;;
        --output-dir) output_dir="$2" ;;
        --repo-dir) repo_dir="$2" ;;
        --cache-dir) cache_dir="$2" ;;
        --origin) origin="$2" ;;
        --label) label="$2" ;;
        --amd64-package) amd64_package="$2" ;;
        --arm64-package) arm64_package="$2" ;;
        --all-package) all_package="$2" ;;
        --jobs) jobs="$2" ;;
        --march) march="$2" ;;
        --profile) profile="$2" ;;
      esac;
      shift 2;
      ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; exit 1 ;;
  esac;
done;

# Resolve and validate the effective contract before loading package hooks or invoking tools.
if [[ -z "$package" || ! "$package" =~ ^[a-z0-9][a-z0-9+.-]+$ ]]; then
  printf '%s\n' 'Supply --package with a valid Debian package directory name (e.g., pnpm or podlet).' >&2;
  exit 1;
fi;
for setting in install_deps skip_fetch no_sign_build override_signing_key ci; do
  case "${!setting}" in
    true|1) printf -v "$setting" '%s' true ;;
    false|0) printf -v "$setting" '%s' false ;;
    *) printf 'Invalid boolean for %s: use true/false or 1/0.\n' "$setting" >&2; exit 1 ;;
  esac;
done;
if [[ "$action" != build && "$action" != repo && "$action" != all ]]; then
  printf '%s\n' 'Invalid action: choose build, repo, or all.' >&2;
  exit 1;
fi;
if [[ "$action" != repo ]] && { [[ ! "$username" =~ [^[:space:]] || "$username" == *[[:cntrl:]\<\>\\]* ]] \
  || [[ ! "$email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; }; then
  printf '%s\n' 'Supply --username (maintainer full name) and a valid --email without control characters.' >&2;
  exit 1;
fi;
if [[ -n "$version" && ! "$version" =~ ^[0-9][A-Za-z0-9.+~:-]*$ ]]; then
  printf '%s\n' 'Invalid Debian version.' >&2;
  exit 1;
fi;
if [[ -n "$jobs" && ! "$jobs" =~ ^[1-9][0-9]*$ ]]; then
  printf '%s\n' '--jobs must be a positive integer.' >&2;
  exit 1;
fi;
if [[ -n "$march" && ( ! "$march" =~ ^[A-Za-z0-9._+-]+$ || "$march" == -* ) ]]; then
  printf 'Invalid --march target: %s\n' "$march" >&2;
  exit 1;
fi;
needs_key=true;
if [[ "$action" == build && "$no_sign_build" == true ]]; then needs_key=false; fi;
if [[ "$override_signing_key" == true && "$action" == build ]]; then
  printf '%s\n' '--override-signing-key applies only to repo/all actions.' >&2;
  exit 1;
fi;
if [[ -n "$signing_key" ]]; then
  if [[ "$signing_key" == *[[:cntrl:]]* ]]; then
    printf '%s\n' 'Supply --gpg-sign-key with a full primary-key fingerprint.' >&2;
    exit 1;
  fi;
  signing_key="$(printf '%s' "$signing_key" | tr -d '[:blank:]' | tr '[:lower:]' '[:upper:]')";
  signing_key="${signing_key#0X}";
fi;
if [[ "$needs_key" == true && ! "$signing_key" =~ ^([[:xdigit:]]{40}|[[:xdigit:]]{64})$ ]]; then
  printf '%s\n' 'Supply --gpg-sign-key with a full primary-key fingerprint.' >&2;
  exit 1;
fi;
if [[ -n "$all_package" && ( -n "$amd64_package" || -n "$arm64_package" ) ]]; then
  printf '%s\n' 'Do not combine --all-package with --amd64-package or --arm64-package.' >&2;
  exit 1;
fi;
if [[ "$action" == repo && -z "$amd64_package" && -z "$arm64_package" && -z "$all_package" ]]; then
  printf '%s\n' 'Repo action requires --amd64-package, --arm64-package, or --all-package.' >&2;
  exit 1;
fi;
if [[ "$action" == build && ( -n "$amd64_package" || -n "$arm64_package" || -n "$all_package" ) ]]; then
  printf '%s\n' 'Existing package inputs apply only to repo/all actions.' >&2;
  exit 1;
fi;
for value in "$output_dir" "$repo_dir" "$cache_dir" "$amd64_package" "$arm64_package" "$all_package"; do
  if [[ "$value" == *[[:cntrl:]]* ]]; then
    printf '%s\n' 'Paths must not contain control characters.' >&2;
    exit 1;
  fi;
done;
if [[ ! -r /etc/os-release ]]; then
  printf '%s\n' 'Run this workflow on native Debian 13.' >&2;
  exit 1;
fi;
# shellcheck source=/dev/null
source /etc/os-release;
if [[ "${ID:-}" != debian || "${VERSION_ID:-}" != 13 ]]; then
  printf '%s\n' 'Run this workflow on native Debian 13.' >&2;
  exit 1;
fi;

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)";
if [[ ! -f "$repo_root/scripts/update-apt-repo.sh" ]]; then
  printf '%s\n' 'Missing workflow helper: scripts/update-apt-repo.sh' >&2;
  exit 1;
fi;
pkg_dir="$repo_root/$package";
if [[ ! -f "$pkg_dir/package.sh" ]]; then
  printf 'Missing package manifest: %s/package.sh\n' "$package" >&2;
  exit 1;
fi;

# Initialize manifest defaults before sourcing the per-package definition.
PKG_NAME="$package";
PKG_SOURCE_DIR="$package";
PKG_ARCHITECTURES=(amd64 arm64);
PKG_REQUIRED_FILES=();
PKG_SOURCE_EXCLUDES=();
PKG_BUILD_DEPS=();
PKG_BUILD_TOOLS=();
PKG_CACHE_MOUNT_REL='';
PKG_LOCKFILES=();
PKG_PROFILES=();
PKG_DEFAULT_PROFILE='';
PKG_PROFILE_ENV_VAR='';
PKG_AMD64_MARCH='x86-64-v3';
PKG_ARM64_MARCH='armv8.2-a+crypto';
PKG_DEFAULT_ORIGIN='Debian Packages';
PKG_DEFAULT_LABEL='Debian Packages';
# shellcheck source=/dev/null
source "$pkg_dir/package.sh";

if [[ ! "$PKG_NAME" =~ ^[a-z0-9][a-z0-9+.-]+$ ]]; then
  printf 'Invalid PKG_NAME in %s/package.sh: %s\n' "$package" "$PKG_NAME" >&2;
  exit 1;
fi;
if [[ ! "$PKG_SOURCE_DIR" =~ ^[A-Za-z0-9._/+-]+$ || "$PKG_SOURCE_DIR" == /* || "$PKG_SOURCE_DIR" =~ (^|/)\.\.?(/|$) ]]; then
  printf 'Invalid PKG_SOURCE_DIR in %s/package.sh: %s\n' "$package" "$PKG_SOURCE_DIR" >&2;
  exit 1;
fi;
if [[ -n "$PKG_CACHE_MOUNT_REL" && ( "$PKG_CACHE_MOUNT_REL" == /* || "$PKG_CACHE_MOUNT_REL" =~ (^|/)\.\.?(/|$) ) ]]; then
  printf 'Invalid PKG_CACHE_MOUNT_REL in %s/package.sh: %s\n' "$package" "$PKG_CACHE_MOUNT_REL" >&2;
  exit 1;
fi;
for pkg_march_var in PKG_AMD64_MARCH PKG_ARM64_MARCH; do
  pkg_march_val="${!pkg_march_var}";
  if [[ -n "$pkg_march_val" && ( ! "$pkg_march_val" =~ ^[A-Za-z0-9._+-]+$ || "$pkg_march_val" == -* ) ]]; then
    printf 'Invalid %s in %s/package.sh: %s\n' "$pkg_march_var" "$package" "$pkg_march_val" >&2;
    exit 1;
  fi;
done;
origin="${origin:-$PKG_DEFAULT_ORIGIN}";
label="${label:-$PKG_DEFAULT_LABEL}";
if [[ ! "$origin" =~ [^[:space:]] || ! "$label" =~ [^[:space:]] \
  || "$origin" == *[[:cntrl:]]* || "$label" == *[[:cntrl:]]* ]]; then
  printf '%s\n' 'Origin and label must be nonempty single-line values.' >&2;
  exit 1;
fi;
if ((${#PKG_PROFILES[@]})); then
  profile="${profile:-$PKG_DEFAULT_PROFILE}";
  valid_profile=false;
  for allowed_profile in "${PKG_PROFILES[@]}"; do
    if [[ "$profile" == "$allowed_profile" ]]; then valid_profile=true; break; fi;
  done;
  if [[ "$valid_profile" != true ]]; then
    printf 'Invalid build profile for %s: choose one of (%s).\n' "$PKG_NAME" "${PKG_PROFILES[*]}" >&2;
    exit 1;
  fi;
elif [[ -n "$profile" ]]; then
  printf 'Package %s does not define custom --profile values.\n' "$PKG_NAME" >&2;
  exit 1;
fi;

is_arch_all=false;
if ((${#PKG_ARCHITECTURES[@]} == 1)) && [[ "${PKG_ARCHITECTURES[0]}" == all ]]; then
  is_arch_all=true;
fi;
if [[ "$is_arch_all" == true && ( -n "$amd64_package" || -n "$arm64_package" ) ]]; then
  printf 'Package %s is Architecture: all; use --all-package instead of --amd64-package/--arm64-package.\n' "$PKG_NAME" >&2;
  exit 1;
fi;
if [[ "$is_arch_all" == true && -n "$march" ]]; then
  printf 'Package %s is Architecture: all and does not accept --march.\n' "$PKG_NAME" >&2;
  exit 1;
fi;
if [[ "$is_arch_all" == false && -n "$all_package" ]]; then
  printf 'Package %s is architecture-specific; use --amd64-package/--arm64-package instead of --all-package.\n' "$PKG_NAME" >&2;
  exit 1;
fi;

upstream_dir="$pkg_dir/$PKG_SOURCE_DIR";
if [[ "$action" != repo ]]; then
  for file in debian/control debian/changelog debian/rules; do
    if [[ ! -f "$pkg_dir/$file" ]]; then
      printf 'Missing package definition file: %s/%s\n' "$package" "$file" >&2;
      exit 1;
    fi;
  done;
  if [[ ! -d "$upstream_dir" ]]; then
    printf 'Missing upstream source directory: %s/%s\n' "$package" "$PKG_SOURCE_DIR" >&2;
    exit 1;
  fi;
  if ((${#PKG_REQUIRED_FILES[@]})); then
    for file in "${PKG_REQUIRED_FILES[@]}"; do
      if [[ ! -f "$upstream_dir/$file" ]]; then
        printf 'Missing required upstream source file: %s/%s/%s\n' "$package" "$PKG_SOURCE_DIR" "$file" >&2;
        exit 1;
      fi;
    done;
  fi;
fi;

# dpkg/coreutils are Essential Debian tools; reject invalid explicit inputs before optional apt-get.
if [[ -n "$version" ]]; then dpkg --validate-version "$version"; fi;
output_dir="$(realpath -m -- "${output_dir:-$repo_root/dist/$package}")";
repo_dir="$(realpath -m -- "${repo_dir:-$repo_root/dist/apt}")";
cache_dir="$(realpath -m -- "${cache_dir:-$repo_root/.cache/$package}")";
for protected in / "$repo_root" "$pkg_dir" "$upstream_dir"; do
  if [[ "$output_dir" == "$protected" || "$cache_dir" == "$protected" || "$repo_dir" == "$protected" ]]; then
    printf '%s\n' 'Output, cache, and repository paths must be dedicated subdirectories, not filesystem/source roots.' >&2;
    exit 1;
  fi;
done;

# Installation is explicit; only this block may elevate privileges or modify system packages.
dependencies=(dpkg-dev binutils coreutils gawk tar);
tools=(bash dpkg dpkg-deb awk sed grep tr mktemp tar realpath nproc cp mv ln chmod mkdir rmdir rm install dirname basename cmp);
if [[ "$action" != repo ]]; then
  dependencies+=(build-essential debhelper ca-certificates devscripts lintian);
  if ((${#PKG_BUILD_DEPS[@]})); then dependencies+=("${PKG_BUILD_DEPS[@]}"); fi;
  tools+=(dh dpkg-buildpackage dpkg-parsechangelog dch dscverify lintian);
  if ((${#PKG_BUILD_TOOLS[@]})); then tools+=("${PKG_BUILD_TOOLS[@]}"); fi;
fi;
if [[ "$needs_key" == true ]]; then
  dependencies+=(gnupg gpgv);
  tools+=(gpg gpgv);
fi;
if [[ "$action" != build ]]; then
  dependencies+=(reprepro);
  tools+=(reprepro);
fi;
if [[ "$install_deps" == true ]]; then
  if ! command -v apt-get >/dev/null 2>&1; then
    printf '%s\n' 'apt-get is required for --install-deps.' >&2;
    exit 1;
  fi;
  elevate=();
  if ((EUID != 0)); then
    if ! command -v sudo >/dev/null 2>&1; then
      printf '%s\n' 'sudo is required to install dependencies from an ordinary account.' >&2;
      exit 1;
    fi;
    elevate=(sudo);
    if [[ "$ci" == true ]]; then elevate+=(-n); fi;
  fi;
  # Guard empty array expansion for Bash 3.2 syntax/test compatibility.
  if ((${#elevate[@]})); then
    "${elevate[@]}" env DEBIAN_FRONTEND=noninteractive apt-get update;
    "${elevate[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${dependencies[@]}";
  else
    DEBIAN_FRONTEND=noninteractive apt-get update;
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${dependencies[@]}";
  fi;
fi;
missing=();
for tool in "${tools[@]}"; do
  if ! command -v "$tool" >/dev/null 2>&1; then missing+=("$tool"); fi;
done;
if ((${#missing[@]})); then
  printf 'Missing required tools: %s\n' "${missing[*]}" >&2;
  printf 'Install system packages with --install-deps, or: sudo apt-get install --no-install-recommends %s\n' "${dependencies[*]}" >&2;
  if [[ "$action" != repo ]] && declare -F pkg_check_missing_tools_hint >/dev/null; then
    pkg_check_missing_tools_hint;
  fi;
  exit 1;
fi;

architecture="$(dpkg --print-architecture)";
if [[ "$architecture" != amd64 && "$architecture" != arm64 ]]; then
  printf 'Unsupported native architecture: %s\n' "$architecture" >&2;
  exit 1;
fi;
if [[ "$is_arch_all" == true ]]; then
  artifact_arch=all;
else
  artifact_arch="$architecture";
  supported_arch=false;
  for allowed_arch in "${PKG_ARCHITECTURES[@]}"; do
    if [[ "$architecture" == "$allowed_arch" ]]; then supported_arch=true; break; fi;
  done;
  if [[ "$supported_arch" != true ]]; then
    printf 'Package %s does not support native architecture: %s\n' "$PKG_NAME" "$architecture" >&2;
    exit 1;
  fi;
  if [[ -z "$march" ]]; then
    if [[ "$architecture" == amd64 ]]; then
      march="$PKG_AMD64_MARCH";
    else
      march="$PKG_ARM64_MARCH";
    fi;
  fi;
fi;

if [[ "$action" != repo ]]; then
  if declare -F pkg_check_toolchain >/dev/null; then
    pkg_check_toolchain;
  fi;
  if [[ ( "$artifact_arch" == amd64 && -n "$amd64_package" ) \
    || ( "$artifact_arch" == arm64 && -n "$arm64_package" ) \
    || ( "$artifact_arch" == all && ( -n "$all_package" || -n "$amd64_package" || -n "$arm64_package" ) ) ]]; then
    printf '%s\n' 'Do not supply an existing package for the architecture being built.' >&2;
    exit 1;
  fi;
  version="${version:-$(dpkg-parsechangelog --file "$pkg_dir/debian/changelog" --show-field Version)}";
fi;
if [[ -n "$version" ]]; then dpkg --validate-version "$version"; fi;
jobs="${jobs:-$(nproc)}";

# Validate all supplied pre-built packages before starting a build or mutating the repository.
batch_version="$version";
packages=();
for input_arch in amd64 arm64 all; do
  case "$input_arch" in
    amd64) input_file="$amd64_package" ;;
    arm64) input_file="$arm64_package" ;;
    all) input_file="$all_package" ;;
  esac;
  if [[ -z "$input_file" ]]; then continue; fi;
  input_file="$(realpath -e -- "$input_file")";
  if [[ ! -f "$input_file" || "$input_file" != *.deb ]]; then
    printf 'Not a .deb file: %s\n' "$input_file" >&2;
    exit 1;
  fi;
  package_name="$(dpkg-deb -f "$input_file" Package)";
  package_arch="$(dpkg-deb -f "$input_file" Architecture)";
  package_version="$(dpkg-deb -f "$input_file" Version)";
  if [[ "$package_name" != "$PKG_NAME" || "$package_arch" != "$input_arch" ]]; then
    printf 'Expected the main %s package for %s: %s\n' "$PKG_NAME" "$input_arch" "$input_file" >&2;
    exit 1;
  fi;
  dpkg --validate-version "$package_version";
  if [[ -n "$batch_version" && "$package_version" != "$batch_version" ]]; then
    printf '%s\n' 'All packages and any requested version must match exactly.' >&2;
    exit 1;
  fi;
  batch_version="$package_version";
  packages+=("$input_file");
done;

work_dir='';
publish_dir='';
artifact_lock='';
trap 'if [[ -n "$work_dir" ]]; then rm -rf -- "$work_dir"; fi; if [[ -n "$publish_dir" ]]; then rm -rf -- "$publish_dir"; fi; if [[ -n "$artifact_lock" ]]; then rmdir -- "$artifact_lock"; fi' EXIT;
trap 'exit 130' INT;
trap 'exit 143' TERM;
if [[ "$action" != repo ]]; then
  artifact_dir="$output_dir/$version/$artifact_arch";
  if [[ -e "$artifact_dir" || -L "$artifact_dir" ]]; then
    printf 'Refusing to replace artifact directory: %s\n' "$artifact_dir" >&2;
    exit 1;
  fi;
  mkdir -p -- "$output_dir/$version";
  if ! mkdir -- "$output_dir/$version/.$artifact_arch.lock"; then
    printf '%s\n' 'Another build owns the artifact lock; check for an active process before removing a stale lock.' >&2;
    exit 1;
  fi;
  artifact_lock="$output_dir/$version/.$artifact_arch.lock";
fi;
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/${PKG_NAME}-workflow.XXXXXX")";

if [[ "$needs_key" == true ]]; then
  gpg_command="$(command -v gpg)";
  if [[ "$ci" == true ]]; then
    # Native tools require an executable signing command, rather than a command with extra arguments.
    mkdir -- "$work_dir/bin";
    printf '#!/usr/bin/env bash\nexec %q --batch --no-tty --pinentry-mode error "$@";\n' "$gpg_command" > "$work_dir/bin/gpg";
    chmod 755 "$work_dir/bin/gpg";
    export PATH="$work_dir/bin:$PATH";
  fi;
  actual_key="$(gpg --batch --with-colons --list-secret-keys "$signing_key" | awk -F: '$1 == "fpr" && !seen { print $10; seen=1 }')";
  if [[ "$actual_key" != "$signing_key" ]]; then
    printf '%s\n' 'The requested primary GPG key is unavailable.' >&2;
    exit 1;
  fi;
  printf '%s signing preflight\n' "$PKG_NAME" > "$work_dir/probe";
  gpg --batch --local-user "$signing_key" --output "$work_dir/probe.sig" --detach-sign "$work_dir/probe";
  gpg --batch --export-options export-minimal --export "$signing_key" > "$work_dir/keyring.gpg";
  if [[ ! -s "$work_dir/keyring.gpg" ]]; then
    printf '%s\n' 'The public signing key export was empty.' >&2;
    exit 1;
  fi;
fi;

if [[ "$action" != repo ]]; then
  # Copy upstream source excluding local state and any upstream debian/, then overlay managed <pkg>/debian/.
  source_dir="$work_dir/source";
  mkdir -- "$source_dir";
  exclusions=(
    --exclude=./.git
    --exclude=./debian
    --exclude=./target
    --exclude=./dist
    --exclude=./reports
    --exclude=./tests
    --exclude=./.debian-cargo-home
    --exclude=./.pytest_cache
  );
  if ((${#PKG_SOURCE_EXCLUDES[@]})); then
    for pattern in "${PKG_SOURCE_EXCLUDES[@]}"; do
      exclusions+=("--exclude=$pattern");
    done;
  fi;
  for directory in "$output_dir" "$repo_dir" "$cache_dir"; do
    if [[ "$directory" == "$upstream_dir/"* ]]; then
      exclusions+=("--exclude=./${directory#"$upstream_dir/"}");
    fi;
  done;
  tar -C "$upstream_dir" "${exclusions[@]}" -cf "$work_dir/source.tar" .;
  tar -C "$source_dir" -xf "$work_dir/source.tar";
  rm -- "$work_dir/source.tar";

  mkdir -- "$source_dir/debian";
  debian_exclusions=(
    --exclude=./.debhelper
    "--exclude=./$PKG_NAME"
    "--exclude=./${PKG_NAME}-dbgsym"
    --exclude=./files
    --exclude=./debhelper-build-stamp
    '--exclude=./*.log'
    '--exclude=./*.substvars'
    '--exclude=./*.debhelper'
  );
  tar -C "$pkg_dir/debian" "${debian_exclusions[@]}" -cf "$work_dir/debian.tar" .;
  tar -C "$source_dir/debian" -xf "$work_dir/debian.tar";
  rm -- "$work_dir/debian.tar";

  if [[ -n "$PKG_CACHE_MOUNT_REL" ]]; then
    mkdir -p -- "$cache_dir";
    mkdir -p -- "$(dirname -- "$source_dir/$PKG_CACHE_MOUNT_REL")";
    ln -s -- "$cache_dir" "$source_dir/$PKG_CACHE_MOUNT_REL";
  fi;
  export DEBFULLNAME="$username" DEBEMAIL="$email";
  export DEB_BUILD_OPTIONS="parallel=$jobs";
  unset DEB_BUILD_PROFILES;
  if [[ "$is_arch_all" == false && -n "$march" ]]; then
    export DEBREPO_MARCH="$march";
  else
    unset DEBREPO_MARCH;
  fi;
  if [[ -n "$PKG_PROFILE_ENV_VAR" && -n "$profile" ]]; then
    export "${PKG_PROFILE_ENV_VAR}=${profile}";
  fi;

  cd -- "$source_dir";
  maintainer="$username <$email>";
  awk -v maintainer="$maintainer" '/^Maintainer:/ { print "Maintainer: " maintainer; count++; next } { print } END { if (count != 1) exit 1 }' \
    debian/control > "$work_dir/control";
  mv -- "$work_dir/control" debian/control;
  # Replace a same-version top entry in the copy, rather than creating duplicate changelog versions.
  previous_version="$(dpkg-parsechangelog --show-field Version)";
  mv -- debian/changelog "$work_dir/previous-changelog";
  dch --no-conf --changelog debian/changelog --create --package "$PKG_NAME" --newversion "$version" --distribution trixie \
    --force-distribution 'Build from the working source for a private APT repository.';
  if [[ "$previous_version" == "$version" ]]; then
    awk -v prefix="${PKG_NAME} (" 'NR == 1 { next } index($0, prefix) == 1 { history=1 } history { print }' \
      "$work_dir/previous-changelog" > "$work_dir/changelog-history";
  else
    cp -- "$work_dir/previous-changelog" "$work_dir/changelog-history";
  fi;
  if [[ -s "$work_dir/changelog-history" ]]; then
    printf '\n' >> debian/changelog;
    while IFS= read -r line || [[ -n "$line" ]]; do printf '%s\n' "$line"; done < "$work_dir/changelog-history" >> debian/changelog;
  fi;

  if declare -F pkg_prepare_build >/dev/null; then
    pkg_prepare_build;
  fi;

  build_options=(--build=binary);
  if [[ "$no_sign_build" == true ]]; then
    build_options+=(--no-sign);
  else
    build_options+=(--sign-backend=gpg "--sign-command=$(command -v gpg)" "--sign-key=$signing_key" --force-sign);
  fi;
  dpkg-buildpackage "${build_options[@]}";

  if ((${#PKG_LOCKFILES[@]})); then
    for lockfile in "${PKG_LOCKFILES[@]}"; do
      cmp -- "$upstream_dir/$lockfile" "$source_dir/$lockfile";
    done;
  fi;

  archive_version="${version#*:}";
  main_package="$work_dir/${PKG_NAME}_${archive_version}_${artifact_arch}.deb";
  changes="$work_dir/${PKG_NAME}_${archive_version}_${architecture}.changes";
  buildinfo="$work_dir/${PKG_NAME}_${archive_version}_${architecture}.buildinfo";
  if [[ "$is_arch_all" == true && ! -s "$changes" && -s "$work_dir/${PKG_NAME}_${archive_version}_all.changes" ]]; then
    changes="$work_dir/${PKG_NAME}_${archive_version}_all.changes";
  fi;
  if [[ "$is_arch_all" == true && ! -s "$buildinfo" && -s "$work_dir/${PKG_NAME}_${archive_version}_all.buildinfo" ]]; then
    buildinfo="$work_dir/${PKG_NAME}_${archive_version}_all.buildinfo";
  fi;
  for file in "$main_package" "$changes" "$buildinfo"; do
    if [[ ! -s "$file" ]]; then printf 'Missing build artifact: %s\n' "$file" >&2; exit 1; fi;
  done;
  for field in Package Version Architecture Maintainer; do
    value="$(dpkg-deb -f "$main_package" "$field")";
    case "$field" in
      Package) expected="$PKG_NAME" ;;
      Version) expected="$version" ;;
      Architecture) expected="$artifact_arch" ;;
      Maintainer) expected="$maintainer" ;;
    esac;
    if [[ "$value" != "$expected" ]]; then
      printf 'Unexpected %s in built package: %s\n' "$field" "$value" >&2;
      exit 1;
    fi;
  done;
  dpkg-deb --info "$main_package";
  dpkg-deb --contents "$main_package";
  lintian "$changes";
  if [[ "$no_sign_build" == true ]]; then
    dscverify --no-conf --no-default-keyrings --nosigcheck "$changes" "$buildinfo";
  else
    dscverify --no-conf --no-default-keyrings --keyring "$work_dir/keyring.gpg" "$changes" "$buildinfo";
    for file in "$changes" "$buildinfo"; do gpgv --keyring "$work_dir/keyring.gpg" "$file"; done;
  fi;
  extracted_dir="$work_dir/extracted";
  dpkg-deb --extract "$main_package" "$extracted_dir";
  if declare -F pkg_smoke_test >/dev/null; then
    pkg_smoke_test;
  fi;

  publish_dir="$(mktemp -d "$output_dir/$version/.$artifact_arch.XXXXXX")";
  shopt -s nullglob;
  artifacts=("$work_dir/"*.deb "$changes" "$buildinfo");
  cp -- "${artifacts[@]}" "$publish_dir/";
  # Stage on the destination filesystem, then publish without replacing another run's artifacts.
  mv -T --no-clobber -- "$publish_dir" "$artifact_dir";
  if [[ -d "$publish_dir" ]]; then
    printf 'Artifact destination appeared during the build: %s\n' "$artifact_dir" >&2;
    exit 1;
  fi;
  publish_dir='';
  main_package="$artifact_dir/$(basename -- "$main_package")";
  packages+=("$main_package");
  printf 'Verified build artifacts: %s\n' "$artifact_dir";
fi;

if [[ "$action" != build ]]; then
  cd -- "$repo_root";
  if [[ ! -f "$repo_dir/conf/distributions" ]]; then
    bash "$repo_root/scripts/update-apt-repo.sh" init --repo-dir "$repo_dir" --signing-key "$signing_key" \
      --origin "$origin" --label "$label";
  fi;
  import_args=(import --repo-dir "$repo_dir" --package "$PKG_NAME" --signing-key "$signing_key");
  if [[ "$override_signing_key" == true ]]; then
    import_args+=(--override-signing-key);
  fi;
  bash "$repo_root/scripts/update-apt-repo.sh" "${import_args[@]}" -- "${packages[@]}";
  reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" check trixie;
  reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" checkpool;
  # A consistent repository can still contain an older package if reprepro skipped an import.
  for package_file in "${packages[@]}"; do
    package_arch="$(dpkg-deb -f "$package_file" Architecture)";
    package_version="$(dpkg-deb -f "$package_file" Version)";
    if [[ "$package_arch" == all ]]; then
      verify_arches=(amd64 arm64);
    else
      verify_arches=("$package_arch");
    fi;
    for check_arch in "${verify_arches[@]}"; do
      # These placeholders are expanded by reprepro, not by the shell.
      # shellcheck disable=SC2016
      installed_version="$(reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" \
        --architecture "$check_arch" --list-format '${version}\n' list trixie "$PKG_NAME")";
      # shellcheck disable=SC2016
      installed_file="$(reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" \
        --architecture "$check_arch" --list-format '${$fullfilename}\n' list trixie "$PKG_NAME")";
      if [[ "$installed_version" != "$package_version" || ! -f "$installed_file" ]] \
        || ! cmp -s -- "$package_file" "$installed_file"; then
        printf 'Repository does not contain the selected %s package with identical contents.\n' "$check_arch" >&2;
        exit 1;
      fi;
    done;
  done;
  for file in InRelease Release.gpg; do
    if [[ "$file" == InRelease ]]; then
      gpgv --keyring "$work_dir/keyring.gpg" "$repo_dir/public/dists/trixie/$file";
    else
      gpgv --keyring "$work_dir/keyring.gpg" "$repo_dir/public/dists/trixie/$file" "$repo_dir/public/dists/trixie/Release";
    fi;
  done;
  printf 'Verified local APT repository: %s/public/\n' "$repo_dir";
fi;
