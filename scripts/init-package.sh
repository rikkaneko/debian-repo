#!/usr/bin/env bash
set -euo pipefail;

package='';
version='';
username="${DEBREPO_USERNAME:-${DEBFULLNAME:-}}";
email="${DEBREPO_EMAIL:-${DEBEMAIL:-}}";
source_dir_rel='';
upstream_url='';
package_class='single';
license_type='';
build_system='auto';
install_deps=false;
ci="${DEBREPO_CI:-${CI:-false}}";

while (($#)); do
  case "$1" in
    --help|-h)
      printf '%s\n' \
        'Usage: init-package.sh --package NAME [OPTIONS]' \
        'Scaffold <pkg>/debian/, <pkg>/package.sh, and <pkg>/docs/debian-packaging.md using official dh_make.' \
        '' \
        '  --package NAME           Required; Debian source/binary package name (lowercase Policy format)' \
        '  --version VERSION        Upstream version (auto-detected from Cargo.toml or package.json if omitted)' \
        '  --username NAME          Maintainer full name (fallback: DEBFULLNAME, git config user.name)' \
        '  --email ADDRESS          Maintainer email (fallback: DEBEMAIL, git config user.email)' \
        '  --source-dir DIR         Upstream subdirectory under <pkg>/ (default: <pkg>)' \
        '  --upstream-url URL       Optional; add git submodule at <pkg>/<source-dir> if absent' \
        '  --class CLASS            Package class: single, indep, or library (default: single)' \
        '  --license TYPE           License passed to dh_make -c (mit maps to expat; e.g. apache, bsd, gpl3)' \
        '  --build-system SYSTEM    auto, rust, cmake, autotools, meson, go, python, or none (default: auto)' \
        '  --install-deps           Permit apt-get install of dh-make, devscripts, debhelper, dpkg-dev, licensecheck' \
        '  --ci                     Require noninteractive sudo (-n) when --install-deps is set' \
        '' \
        'Runs dh_make inside an isolated temporary directory so upstream repositories remain clean.' \
        'Refuses to overwrite existing <pkg>/debian or <pkg>/package.sh.' \
        'Follow docs/new-package-guideline.md after scaffolding to finalize debian/ and package.sh.' \
        '' \
        'Example: init-package.sh --package nodejs --source-dir node --version 22.14.0 --license mit --build-system autotools' \
        'Example: init-package.sh --package mytool --upstream-url https://github.com/org/mytool.git --license apache';
      exit 0;
      ;;
    --install-deps) install_deps=true; shift ;;
    --ci) ci=true; shift ;;
    --package|--version|--username|--email|--source-dir|--upstream-url|--class|--license|--build-system)
      if (($# < 2)) || [[ -z "$2" || "$2" == --* ]]; then
        printf 'Missing value for %s\n' "$1" >&2;
        exit 1;
      fi;
      case "$1" in
        --package) package="$2" ;;
        --version) version="$2" ;;
        --username) username="$2" ;;
        --email) email="$2" ;;
        --source-dir) source_dir_rel="$2" ;;
        --upstream-url) upstream_url="$2" ;;
        --class) package_class="$2" ;;
        --license) license_type="$2" ;;
        --build-system) build_system="$2" ;;
      esac;
      shift 2;
      ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; exit 1 ;;
  esac;
done;

case "$ci" in
  true|1) ci=true ;;
  false|0) ci=false ;;
  *) printf '%s\n' 'Invalid boolean for ci: use true/false or 1/0.' >&2; exit 1 ;;
esac;
if [[ -z "$package" || ! "$package" =~ ^[a-z0-9][a-z0-9+.-]+$ ]]; then
  printf '%s\n' 'Supply --package with a valid Debian package name (lowercase alphanumeric, +, ., -).' >&2;
  exit 1;
fi;
source_dir_rel="${source_dir_rel:-$package}";
if [[ ! "$source_dir_rel" =~ ^[A-Za-z0-9._/+-]+$ || "$source_dir_rel" == /* || "$source_dir_rel" =~ (^|/)\.\.?(/|$) ]]; then
  printf 'Invalid --source-dir value: %s\n' "$source_dir_rel" >&2;
  exit 1;
fi;
case "$package_class" in
  single) dh_make_class='--single'; default_arch='amd64 arm64'; pkg_arches='amd64 arm64' ;;
  indep) dh_make_class='--indep'; default_arch='all'; pkg_arches='all' ;;
  library) dh_make_class='--library'; default_arch='amd64 arm64'; pkg_arches='amd64 arm64' ;;
  *) printf '%s\n' 'Invalid --class: choose single, indep, or library.' >&2; exit 1 ;;
esac;
dh_make_license='';
if [[ -n "$license_type" ]]; then
  normalized_license="$(printf '%s' "$license_type" | tr '[:upper:]' '[:lower:]')";
  case "$normalized_license" in
    mit) dh_make_license='expat' ;;
    apache|artistic|bsd|expat|gpl|gpl2|gpl3|isc|lgpl|lgpl2|lgpl3|custom) dh_make_license="$normalized_license" ;;
    *) printf 'Unsupported --license for dh_make: %s (use mit/expat, apache, artistic, bsd, gpl, gpl2, gpl3, isc, lgpl, lgpl2, lgpl3, or custom).\n' "$license_type" >&2; exit 1 ;;
  esac;
fi;
case "$build_system" in
  auto|rust|cmake|autotools|meson|go|python|none) ;;
  *) printf '%s\n' 'Invalid --build-system: choose auto, rust, cmake, autotools, meson, go, python, or none.' >&2; exit 1 ;;
esac;
if [[ -n "$upstream_url" ]]; then
  if [[ "$upstream_url" == *[[:cntrl:]]* || "$upstream_url" == -* ]]; then
    printf '%s\n' 'Invalid --upstream-url: must not contain control characters or start with a dash.' >&2;
    exit 1;
  fi;
fi;

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)";
if [[ -z "$username" ]] && command -v git >/dev/null 2>&1; then
  username="$(git -C "$repo_root" config --get user.name 2>/dev/null || true)";
fi;
if [[ -z "$email" ]] && command -v git >/dev/null 2>&1; then
  email="$(git -C "$repo_root" config --get user.email 2>/dev/null || true)";
fi;
if [[ ! "$username" =~ [^[:space:]] || "$username" == *[[:cntrl:]\<\>\\]* ]] \
  || [[ ! "$email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
  printf '%s\n' 'Supply --username (maintainer full name) and a valid --email, or configure DEBFULLNAME/DEBEMAIL or git user.name/user.email.' >&2;
  exit 1;
fi;

pkg_dir="$repo_root/$package";
upstream_dir="$pkg_dir/$source_dir_rel";
if [[ -e "$pkg_dir/debian" || -L "$pkg_dir/debian" || -e "$pkg_dir/package.sh" || -L "$pkg_dir/package.sh" ]]; then
  printf 'Refusing to overwrite existing packaging files under %s/\n' "$package" >&2;
  exit 1;
fi;

# Optional dependency installation is explicit and restricted to official Debian scaffolding packages.
dependencies=(dh-make devscripts debhelper dpkg-dev licensecheck);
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
  if ((${#elevate[@]})); then
    "${elevate[@]}" env DEBIAN_FRONTEND=noninteractive apt-get update;
    "${elevate[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${dependencies[@]}";
  else
    DEBIAN_FRONTEND=noninteractive apt-get update;
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${dependencies[@]}";
  fi;
fi;

missing=();
for tool in dh_make awk sed tr mktemp mkdir cp mv rm chmod; do
  if ! command -v "$tool" >/dev/null 2>&1; then missing+=("$tool"); fi;
done;
if ((${#missing[@]})); then
  printf 'Missing required tools: %s\n' "${missing[*]}" >&2;
  printf 'Install on Debian with --install-deps, or: sudo apt-get install --no-install-recommends %s\n' "${dependencies[*]}" >&2;
  exit 1;
fi;

# Optionally register the upstream repository as a git submodule before inspecting files.
if [[ -n "$upstream_url" && ! -d "$upstream_dir" ]]; then
  if ! command -v git >/dev/null 2>&1; then
    printf '%s\n' 'git is required to add an upstream submodule with --upstream-url.' >&2;
    exit 1;
  fi;
  mkdir -p -- "$pkg_dir";
  git -C "$repo_root" submodule add -- "$upstream_url" "$package/$source_dir_rel";
fi;

# Auto-detect upstream version from common manifests when --version is omitted.
if [[ -z "$version" && -d "$upstream_dir" ]]; then
  if [[ -f "$upstream_dir/Cargo.toml" ]]; then
    version="$(awk '
      /^\[package\][[:space:]]*$/ { in_pkg=1; next }
      /^\[/ { in_pkg=0 }
      in_pkg && /^[[:space:]]*version[[:space:]]*=[[:space:]]*"/ {
        sub(/^[^"]*"/, "");
        sub(/".*$/, "");
        print;
        exit;
      }
    ' "$upstream_dir/Cargo.toml")";
  elif [[ -f "$upstream_dir/package.json" ]]; then
    version="$(awk '
      /"version"[[:space:]]*:[[:space:]]*"/ {
        sub(/^.*"version"[[:space:]]*:[[:space:]]*"/, "");
        sub(/".*$/, "");
        print;
        exit;
      }
    ' "$upstream_dir/package.json")";
  fi;
fi;
if [[ -z "$version" ]]; then
  printf '%s\n' 'Supply --version (upstream version could not be auto-detected).' >&2;
  exit 1;
fi;
if [[ ! "$version" =~ ^[0-9][A-Za-z0-9.+~]*$ ]]; then
  printf 'Invalid upstream version (omit the Debian -1 revision): %s\n' "$version" >&2;
  exit 1;
fi;
if command -v dpkg >/dev/null 2>&1; then
  dpkg --validate-version "${version}-1";
fi;

# Auto-detect the upstream build system when requested.
if [[ "$build_system" == auto ]]; then
  if [[ -f "$upstream_dir/Cargo.toml" ]]; then
    build_system='rust';
  elif [[ -f "$upstream_dir/CMakeLists.txt" ]]; then
    build_system='cmake';
  elif [[ -f "$upstream_dir/meson.build" ]]; then
    build_system='meson';
  elif [[ -f "$upstream_dir/go.mod" ]]; then
    build_system='go';
  elif [[ -f "$upstream_dir/pyproject.toml" || -f "$upstream_dir/setup.py" ]]; then
    build_system='python';
  elif [[ -f "$upstream_dir/configure" || -f "$upstream_dir/configure.ac" || -f "$upstream_dir/Makefile.am" ]]; then
    build_system='autotools';
  else
    build_system='none';
  fi;
fi;

work_dir='';
trap 'if [[ -n "$work_dir" ]]; then rm -rf -- "$work_dir"; fi' EXIT;
trap 'exit 130' INT;
trap 'exit 143' TERM;
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/init-pkg-${package}.XXXXXX")";

# Run official dh_make inside an isolated temp directory so the upstream checkout is never modified.
staging_dir="$work_dir/${package}-${version}";
mkdir -- "$staging_dir";
dh_make_args=(--packagename "${package}_${version}" "$dh_make_class" --createorig --yes);
if [[ -n "$dh_make_license" ]]; then
  dh_make_args+=(--copyright "$dh_make_license");
fi;
(
  cd -- "$staging_dir";
  DEBFULLNAME="$username" DEBEMAIL="$email" dh_make "${dh_make_args[@]}";
);
if [[ ! -d "$staging_dir/debian" ]]; then
  printf '%s\n' 'dh_make did not produce a debian/ directory.' >&2;
  exit 1;
fi;

# Remove dh_make example boilerplate while keeping canonical policy files.
shopt -s nullglob;
boilerplate=(
  "$staging_dir/debian/"*.ex
  "$staging_dir/debian/"*.EX
  "$staging_dir/debian/README.Debian"
  "$staging_dir/debian/README.source"
  "$staging_dir/debian/${package}-docs.docs"
);
if ((${#boilerplate[@]})); then
  rm -f -- "${boilerplate[@]}";
fi;
shopt -u nullglob;

mkdir -p -- "$staging_dir/debian/source";
printf '%s\n' '3.0 (quilt)' > "$staging_dir/debian/source/format";
if [[ -f "$staging_dir/debian/rules" ]]; then
  chmod 755 "$staging_dir/debian/rules";
fi;

# Normalize Architecture and Maintainer in dh_make's generated control file for this repository's targets.
if [[ -f "$staging_dir/debian/control" ]]; then
  awk -v arch="$default_arch" -v maint="$username <$email>" '
    /^Maintainer:/ { print "Maintainer: " maint; next }
    /^Architecture:/ { print "Architecture: " arch; next }
    { print }
  ' "$staging_dir/debian/control" > "$work_dir/control";
  mv -- "$work_dir/control" "$staging_dir/debian/control";
fi;

# Mark the initial changelog entry UNRELEASED using official dch when available.
if [[ -f "$staging_dir/debian/changelog" ]]; then
  if command -v dch >/dev/null 2>&1; then
    (
      cd -- "$staging_dir";
      # dch --create requires the target changelog file not to exist yet.
      rm -f -- debian/changelog;
      DEBFULLNAME="$username" DEBEMAIL="$email" dch --no-conf --changelog debian/changelog \
        --create --package "$package" --newversion "${version}-1" --distribution UNRELEASED \
        'Initial Debian packaging definition.';
    );
  fi;
fi;

if [[ ! -f "$staging_dir/debian/clean" ]]; then
  printf '%s\n' '# List generated build directories to remove on dh_clean (relative to source root).' > "$staging_dir/debian/clean";
fi;
if [[ ! -f "$staging_dir/debian/${package}.install" ]]; then
  printf '# Install built files into package paths, e.g.:\n# build/%s usr/bin\n' "$package" > "$staging_dir/debian/${package}.install";
fi;
if [[ ! -f "$staging_dir/debian/${package}.docs" ]]; then
  if [[ -f "$upstream_dir/README.md" ]]; then
    printf '%s\n' 'README.md' > "$staging_dir/debian/${package}.docs";
  elif [[ -f "$upstream_dir/README" ]]; then
    printf '%s\n' 'README' > "$staging_dir/debian/${package}.docs";
  else
    printf '%s\n' '# List upstream documentation files to install under /usr/share/doc/.' > "$staging_dir/debian/${package}.docs";
  fi;
fi;

# Select build-system-appropriate package.sh defaults.
required_files_snippet='';
build_deps_snippet='';
build_tools_snippet='';
cache_mount_rel='';
lockfiles_snippet='';
prepare_hook_snippet='';
case "$build_system" in
  rust)
    required_files_snippet=$'  Cargo.toml\n  Cargo.lock';
    build_deps_snippet='cargo rustc jq';
    build_tools_snippet='cargo rustc jq';
    cache_mount_rel='.debian-cargo-home';
    lockfiles_snippet='Cargo.lock';
    IFS= read -r -d '' prepare_hook_snippet <<'EOF' || true;
# Verify the native Rust compiler matches the host architecture.
pkg_check_toolchain() {
  local rust_target rust_host;
  case "$architecture" in
    amd64) rust_target=x86_64-unknown-linux-gnu ;;
    arm64) rust_target=aarch64-unknown-linux-gnu ;;
    *) printf 'Unsupported native architecture: %s\n' "$architecture" >&2; exit 1 ;;
  esac;
  rust_host="$(rustc -vV | awk '/^host: / { print $2 }')";
  if [[ "$rust_host" != "$rust_target" ]]; then
    printf 'Expected native Rust compiler %s; got %s.\n' "$rust_target" "$rust_host" >&2;
    exit 1;
  fi;
}

# Prefetch Cargo dependencies before running offline dpkg-buildpackage.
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
EOF
    ;;
  cmake)
    required_files_snippet='  CMakeLists.txt';
    build_deps_snippet='cmake ninja-build pkg-config';
    build_tools_snippet='cmake ninja pkg-config';
    ;;
  meson)
    required_files_snippet='  meson.build';
    build_deps_snippet='meson ninja-build pkg-config';
    build_tools_snippet='meson ninja pkg-config';
    ;;
  go)
    required_files_snippet=$'  go.mod\n  go.sum';
    build_deps_snippet='golang-go';
    build_tools_snippet='go';
    cache_mount_rel='.debian-go-cache';
    lockfiles_snippet='go.sum';
    IFS= read -r -d '' prepare_hook_snippet <<'EOF' || true;
# Populate Go module cache before offline dpkg-buildpackage execution.
pkg_prepare_build() {
  export GOPATH="$source_dir/.debian-go-cache/gopath";
  export GOMODCACHE="$source_dir/.debian-go-cache/pkg/mod";
  export GOCACHE="$source_dir/.debian-go-cache/gocache";
  if [[ "$skip_fetch" == false ]]; then
    go mod download;
  fi;
  export GOPROXY='off';
}
EOF
    ;;
  python)
    required_files_snippet='  pyproject.toml';
    build_deps_snippet='python3 dh-python pybuild-plugin-pyproject';
    build_tools_snippet='python3';
    ;;
  autotools)
    required_files_snippet='';
    build_deps_snippet='autoconf automake libtool pkg-config';
    build_tools_snippet='make pkg-config';
    ;;
  none)
    required_files_snippet='';
    build_deps_snippet='';
    build_tools_snippet='';
    ;;
esac;

mkdir -p -- "$pkg_dir" "$pkg_dir/docs";
mv -- "$staging_dir/debian" "$pkg_dir/debian";

{
  printf '# Package manifest for %s. Sourced by scripts/package-debian.sh.\n' "$package";
  printf '# Generated by scripts/init-package.sh (build system: %s). Review with docs/new-package-guideline.md.\n\n' "$build_system";
  printf "# shellcheck disable=SC2034\nPKG_NAME='%s';\n" "$package";
  printf "# shellcheck disable=SC2034\nPKG_SOURCE_DIR='%s';\n" "$source_dir_rel";
  printf '# shellcheck disable=SC2034\nPKG_ARCHITECTURES=(%s);\n' "$pkg_arches";
  if [[ -n "$required_files_snippet" ]]; then
    printf '# shellcheck disable=SC2034\nPKG_REQUIRED_FILES=(\n%s\n);\n' "$required_files_snippet";
  else
    printf '# shellcheck disable=SC2034\nPKG_REQUIRED_FILES=();\n';
  fi;
  printf '# shellcheck disable=SC2034\nPKG_SOURCE_EXCLUDES=();\n';
  printf '# shellcheck disable=SC2034\nPKG_BUILD_DEPS=(%s);\n' "$build_deps_snippet";
  printf '# shellcheck disable=SC2034\nPKG_BUILD_TOOLS=(%s);\n' "$build_tools_snippet";
  printf "# shellcheck disable=SC2034\nPKG_CACHE_MOUNT_REL='%s';\n" "$cache_mount_rel";
  printf '# shellcheck disable=SC2034\nPKG_LOCKFILES=(%s);\n' "$lockfiles_snippet";
  printf '# shellcheck disable=SC2034\nPKG_PROFILES=();\n';
  printf "# shellcheck disable=SC2034\nPKG_DEFAULT_PROFILE='';\n";
  printf "# shellcheck disable=SC2034\nPKG_PROFILE_ENV_VAR='';\n";
  if [[ "$package_class" != indep ]]; then
    printf "# Default microarchitecture targets; override per package here or per build with --march / DEBREPO_MARCH.\n";
    printf "# shellcheck disable=SC2034\nPKG_AMD64_MARCH='x86-64-v3';\n";
    printf "# shellcheck disable=SC2034\nPKG_ARM64_MARCH='armv8.2-a+crypto';\n";
  fi;
  printf "# shellcheck disable=SC2034\nPKG_DEFAULT_ORIGIN='Debian Packages';\n";
  printf "# shellcheck disable=SC2034\nPKG_DEFAULT_LABEL='Debian Packages';\n";
  if [[ -n "$prepare_hook_snippet" ]]; then
    printf '\n%s' "$prepare_hook_snippet";
  fi;
  cat <<EOF

# Verify the extracted package payload offline before publishing artifacts.
pkg_smoke_test() {
  if [[ ! -x "\$extracted_dir/usr/bin/$package" ]]; then
    printf 'Expected executable /usr/bin/%s in extracted package.\\n' '$package' >&2;
    exit 1;
  fi;
  "\$extracted_dir/usr/bin/$package" --version;
}
EOF
} > "$pkg_dir/package.sh";

if [[ ! -f "$pkg_dir/docs/debian-packaging.md" ]]; then
  cat > "$pkg_dir/docs/debian-packaging.md" <<EOF
# Debian 13 Packaging Notes: $package

Package-specific notes for \`$package\` (upstream checkout at \`$package/$source_dir_rel/\`).
For shared Debian 13 workflow commands, APT repository management, rsync/S3 upload, and client setup, see [docs/debian-packaging.md](../../docs/debian-packaging.md).

## Build Quick Start

\`\`\`sh
bash scripts/package-debian.sh \\
  --package $package \\
  --username 'Your Name' \\
  --email 'you@example.com' \\
  --gpg-sign-key 'YOUR_FULL_PRIMARY_KEY_FINGERPRINT' \\
  --repo-dir /srv/debian-repository;
\`\`\`

## Package-Specific Requirements

- **Detected build system:** \`$build_system\`
- **Target architectures:** \`$default_arch\`
- **Target microarchitectures:** Defaults to \`x86-64-v3\` (\`amd64\`) and \`armv8.2-a+crypto\` (\`arm64\`) for compiled packages; override via \`--march\` / \`DEBREPO_MARCH\` or \`PKG_AMD64_MARCH\` / \`PKG_ARM64_MARCH\` in \`$package/package.sh\`.
- **Runtime dependencies:** Shared libraries calculated via \`\${shlibs:Depends}\`; document any \`Recommends\` / \`Suggests\` here.
- **Lintian notes:** Document any expected warnings or justified overrides in \`$package/debian/${package}.lintian-overrides\`.
- **Smoke check:** Document how \`pkg_smoke_test\` in \`$package/package.sh\` validates the extracted binary offline.
EOF
fi;

printf 'Scaffolded packaging definition for %s (%s-1, build-system=%s):\n' "$package" "$version" "$build_system";
printf '  - %s/debian/\n' "$package";
printf '  - %s/package.sh\n' "$package";
printf '  - %s/docs/debian-packaging.md\n' "$package";
if command -v licensecheck >/dev/null 2>&1 && [[ -d "$upstream_dir" ]]; then
  printf '\nLicense scan summary (verify against upstream LICENSE files for %s/debian/copyright):\n' "$package";
  licensecheck --shortname-scheme=spdx --maxdepth 2 "$upstream_dir" 2>/dev/null | head -n 20 || true;
fi;
printf '\nNext steps (see docs/new-package-guideline.md):\n';
printf '  1. Complete %s/debian/control (Section, Homepage, Build-Depends, Description).\n' "$package";
printf '  2. Customize %s/debian/rules for offline Debian 13 builds.\n' "$package";
printf '  3. Complete %s/debian/copyright in DEP-5 format.\n' "$package";
printf '  4. Finalize %s/debian/%s.install, %s.docs, and %s/package.sh hooks.\n' "$package" "$package" "$package" "$package";
printf '  5. Add tests in tests/test_debian_workflow.py and verify on native Debian 13.\n';
