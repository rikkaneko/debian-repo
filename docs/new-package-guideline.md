# New Package Onboarding Guideline (LLM and Maintainer Playbook)

Use this playbook when adding a new Debian 13 (Trixie) package `<pkg>` to this repository. Follow the steps in order. Never commit packaging files into upstream git submodules.

## Quick-Start Checklist

1. Inspect the upstream checkout under `<pkg>/<source-dir>/` (build system, version source, toolchain requirements, licenses, runtime binaries/libraries).
2. Run `scripts/init-package.sh` (which invokes official Debian `dh_make` and `dch` in an isolated temp directory) to generate `<pkg>/debian/`, `<pkg>/package.sh`, and `<pkg>/docs/debian-packaging.md`.
3. Finalize `<pkg>/debian/control`, `<pkg>/debian/rules`, `<pkg>/debian/copyright`, `<pkg>/debian/<pkg>.install`, `<pkg>/debian/<pkg>.docs`, `<pkg>/debian/clean`, and (only if strictly justified) `<pkg>/debian/<pkg>.lintian-overrides`.
4. Implement `<pkg>/package.sh` variables and lifecycle hooks (`pkg_check_toolchain`, `pkg_prepare_build`, and optional `pkg_check_missing_tools_hint`).
5. Document package-specific quirks in `<pkg>/docs/debian-packaging.md`.
6. Add metadata and workflow test coverage in `tests/test_debian_workflow.py` and run `bash -n`, `shellcheck`, and `pytest`.
7. Verify with a native Debian 13 build (`--action build --no-sign-build`), Lintian inspection, and install/remove test on both `amd64` and `arm64` (or `all` for architecture-independent packages).

## Non-Negotiable Repository Invariants

- **Upstream submodules are read-only:** Never add `debian/`, `scripts/`, `docs/`, or commits inside `<pkg>/<source-dir>/`. `scripts/package-debian.sh` automatically excludes `./debian` from the upstream copy and overlays `<pkg>/debian/` inside a temporary directory.
- **No network access during `dpkg-buildpackage`:** Prefetch all external dependencies in `pkg_prepare_build` (skipped when `--skip-fetch` is set) into the mounted cache directory, then enforce offline build flags inside `debian/rules`.
- **Native Debian 13 builds only:** Target Debian 13 (Trixie) natively on `amd64` and `arm64` (or `all` for arch-independent packages). Reject cross-compilation in `debian/rules`.
- **Default microarchitecture baselines (with overrides):** Compiled binaries target `x86-64-v3` on `amd64` and `armv8.2-a+crypto` on `arm64` by default via `DEBREPO_MARCH`. Every compiled package's `debian/rules` must honor `DEBREPO_MARCH` (including `baseline` to revert to Debian 13's standard baseline) so operators or specific packages can override when needed.
- **Dynamic shared-library dependencies:** Always use `Depends: ${shlibs:Depends}, ${misc:Depends}` for compiled binaries. Never hardcode `libc6` or shared library SONAME versions.
- **Immutability and verification:** Do not mutate lockfiles during builds, run the upstream project's official test suite offline inside `override_dh_auto_test` in `debian/rules` (do not add separate post-build smoke tests in `package.sh`), do not skip tests silently, do not silence Lintian errors without written justification, and never commit `dist/`, `.cache/`, `.deb`, or private keys.
- **Coding style:** 2-space soft tabs, semicolons on Bash statements, concise explanatory comments, no emojis, and strict Python `typing` annotations in tests.

## Step 1: Inspect the Upstream Repository

Before running `scripts/init-package.sh`, inspect `<pkg>/<source-dir>/` and record:

1. **Upstream source path:** Standard layout is `<pkg>/<pkg>/`, or `<pkg>/<upstream-name>/` (for example, `nodejs/node/`).
2. **Build system and entrypoints:**
   - Rust: `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml` (compare pinned Rust channel against Debian 13's `rustc` 1.85.1!).
   - CMake / Meson / Autotools / Make: `CMakeLists.txt`, `meson.build`, `configure`, `Makefile`.
   - Go: `go.mod`, `go.sum` (compare Go version against Debian 13's `golang-go`).
   - Python / Script: `pyproject.toml`, `setup.py`, standalone executables (`Architecture: all` if pure scripts).
3. **Version authority:** Identify the canonical upstream version file(s) (`Cargo.toml`, `package.json`, `configure.ac`, header files) to populate the initial `debian/changelog` version accurately.
4. **Native C/system libraries:** Identify C compilers, `cmake`, `pkg-config`, `-dev` libraries, or bundled vendored libraries (which may trigger Lintian `embedded-library` checks).
5. **Licenses and notices:** Read `LICENSE*`, `COPYING*`, `NOTICE*`, `THIRD-PARTY-NOTICES*`, and vendored directories so `debian/copyright` is accurate.
6. **Official test suite:** Identify the upstream project's official offline unit/test command to run inside `override_dh_auto_test` in `debian/rules` (excluding tests that require live network access or unrelated monorepo components).

## Step 2: Scaffold with Official `dh_make` via `scripts/init-package.sh`

Run `scripts/init-package.sh` (on Debian 13 with `dh-make` and `devscripts` installed, or add `--install-deps`):

```sh
# Example: existing upstream submodule at nodejs/node
bash scripts/init-package.sh \
  --package nodejs \
  --source-dir node \
  --version 22.14.0 \
  --license mit \
  --build-system autotools;

# Example: attach a new upstream git submodule and scaffold in one step
bash scripts/init-package.sh \
  --package mytool \
  --upstream-url https://github.com/example/mytool.git \
  --license apache;

# Example: architecture-independent script package
bash scripts/init-package.sh \
  --package myscript \
  --version 1.0.0 \
  --class indep \
  --license mit \
  --build-system none;
```

What `scripts/init-package.sh` does:
- Invokes official `dh_make` (`--packagename`, `--single`/`--indep`/`--library`, `--createorig`, `--yes`, optional `--copyright`) inside a temporary staging directory so `<pkg>/<source-dir>/` is never dirtied.
- Removes `*.ex`, `*.EX`, `README.Debian`, and `README.source` template clutter.
- Normalizes `debian/source/format` (`3.0 (quilt)`), `debian/rules` (`0755`), `debian/control` (`Maintainer`, `Architecture`), and `debian/changelog` (`UNRELEASED` via `dch`).
- Runs `licensecheck` (when installed) and prints a license summary.
- Generates `<pkg>/package.sh` and `<pkg>/docs/debian-packaging.md` without overwriting existing files.

## Step 3: Finalize `<pkg>/debian/`

Review and complete every file under `<pkg>/debian/`:

### `debian/control`
- `Source:` and `Package:` match `<pkg>`.
- `Section:` accurate Debian section (`devel`, `utils`, `net`, `admin`, `interpreters`, etc.).
- `Priority: optional`, `Standards-Version: 4.7.0`, `Rules-Requires-Root: no`.
- `Build-Depends:` includes `debhelper-compat (= 13)` plus exact Debian build packages. For Rust packages that should work with either Debian's `rustc`/`cargo` or a `rustup`/local toolchain on `PATH` (as in `pnpm` and `podlet`), omit `cargo` and `rustc` from `Build-Depends:`, define `DEB_HOST_RUST_TYPE` inline in `debian/rules` (avoiding `/usr/share/rustc/architecture.mk`), and validate the minimum `rustc` version inside `pkg_check_toolchain`.
- `Architecture:` set to `amd64 arm64` for compiled binaries or `all` for architecture-independent packages.
- `Depends:` `${shlibs:Depends}, ${misc:Depends}` for compiled binaries, or `${misc:Depends}` plus runtime interpreter for `Architecture: all`.
- `Recommends:` / `Suggests:` only genuine optional runtime companions (`ca-certificates`, `git`, `podman`, etc.).
- `Description:` short one-line synopsis (< 80 chars, no leading package name) followed by indented multi-line description.

### `debian/rules`
- Must be executable (`chmod 755`), start with `#!/usr/bin/make -f`, and include `/usr/share/dpkg/architecture.mk` and `/usr/share/dpkg/buildflags.mk`.
- Set `export DEB_BUILD_MAINT_OPTIONS := hardening=+all` for compiled binaries.
- Guard native-only builds for `amd64` / `arm64` and apply default microarchitecture targets (`x86-64-v3` on `amd64`, `armv8.2-a+crypto` on `arm64`) with override support:
  ```makefile
  ifeq ($(DEB_HOST_ARCH),amd64)
  DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),x86-64-v3)
  else ifeq ($(DEB_HOST_ARCH),arm64)
  DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),armv8.2-a+crypto)
  else
  $(error Unsupported architecture $(DEB_HOST_ARCH); use amd64 or arm64)
  endif
  ifneq ($(DEB_BUILD_ARCH),$(DEB_HOST_ARCH))
  $(error Cross-compilation is not supported; build on the target architecture)
  endif

  # Forward target microarchitecture into C/C++ builds before including buildflags.mk.
  ifneq ($(DEBREPO_MARCH),baseline)
  export DEB_CFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)
  export DEB_CXXFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)
  endif
  ```
- Compiler flag mapping for `DEBREPO_MARCH`:

  | `DEBREPO_MARCH` value | C/C++ (GCC 14 / Clang) | Rust (`rustc` / `ARCH_RUSTFLAGS`) | Go (`GOAMD64` / `GOARM64`) |
  | --- | --- | --- | --- |
  | `x86-64-v3` (`amd64` default) | `-march=x86-64-v3` | `-C target-cpu=x86-64-v3` | `GOAMD64=v3` |
  | `armv8.2-a+crypto` (`arm64` default) | `-march=armv8.2-a+crypto` | `-C target-feature=+lse,+rdm,+dpb,+aes,+sha2` | `GOARM64=v8.2,crypto` |
  | `armv8.2-a` | `-march=armv8.2-a` | `-C target-feature=+lse,+rdm,+dpb` | `GOARM64=v8.2` |
  | `armv8-a` | `-march=armv8-a` | `-C target-cpu=generic` | `GOARM64=v8.0` |
  | `baseline` | *(none)* | *(none)* | *(toolchain default)* |
  | Custom (e.g., `x86-64-v2`, `x86-64-v4`, `native`) | `-march=<target>` | `-C target-cpu=<target>` (or `DEBREPO_RUSTFLAGS`) | Per-package mapping |

  For Rust on `arm64`, use `-C target-feature=+lse,+rdm,+dpb,+aes,+sha2` rather than `+v8.2a,+crypto` (which emit unstable/unknown feature warnings on stable `rustc`), and support an optional `ifdef DEBREPO_RUSTFLAGS` override in `debian/rules`.
- Respect `DEB_BUILD_OPTIONS` parallelism (`JOBS := $(or $(patsubst parallel=%,%,$(filter parallel=%,$(DEB_BUILD_OPTIONS))),1)`) and `nocheck` for `override_dh_auto_test`.
- Keep prefetch caches intact across `override_dh_clean` (for example, `dh_clean --exclude=.debian-cargo-home`).
- Build-system patterns:
  - **Rust (Debian `rustc`):** See [podlet/debian/rules](../podlet/debian/rules).
  - **Rust (pinned `rustup` + profiles):** See [pnpm/debian/rules](../pnpm/debian/rules).
  - **CMake:** `dh $@ --buildsystem=cmake` (or `--buildsystem=cmake+ninja`) with `DEB_CFLAGS_MAINT_APPEND` / `DEB_CXXFLAGS_MAINT_APPEND`, `-DCMAKE_BUILD_TYPE=Release`, and offline/no-fetch flags (`-DFETCHCONTENT_FULLY_DISCONNECTED=ON`).
  - **Autotools / Node.js-style `configure`:** `dh $@ --buildsystem=none` or `autoconf`, propagating `CFLAGS`/`CXXFLAGS` from `buildflags.mk`, passing `--prefix=/usr`, respecting `$(JOBS)` in `override_dh_auto_build`, and `DESTDIR=$(CURDIR)/debian/<pkg>` in `override_dh_auto_install`.
  - **Go:** Set `GOPROXY=off`, map `DEBREPO_MARCH` to `GOAMD64` (`v3` by default on `amd64`) or `GOARM64` (`v8.2,crypto` by default on `arm64`), set `CGO_ENABLED=0` (or explicit hardening + `-march` flags if CGO is needed), point `GOCACHE`/`GOMODCACHE` into mounted `.debian-go-cache`, and use `-trimpath`.
  - **Arch-independent scripts:** `dh $@ --buildsystem=none` with `<pkg>.install` placing scripts in `usr/bin` or `usr/share/<pkg>` (no `DEBREPO_MARCH` needed).

### `debian/copyright`
- Must use DEP-5 format (`Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/`).
- Include `Upstream-Name`, `Source`, `Files: *`, any differently licensed subtrees or vendored code, and `Files: debian/*`.
- Include full license texts or reference `/usr/share/common-licenses/` (Apache-2.0, GPL-2, GPL-3, LGPL-2.1, LGPL-3, etc.).

### `debian/<pkg>.install`, `debian/<pkg>.docs`, `debian/clean`, `debian/<pkg>.lintian-overrides`
- `<pkg>.install`: map built binaries/assets to destination paths without leading `/` (for example, `usr/bin`).
- `<pkg>.docs`: list upstream docs (`README.md`, `THIRD-PARTY-NOTICES.md`) to install under `/usr/share/doc/<pkg>/`.
- `clean`: list generated build output directories (for example, `target/debian/` or `build/`), never the prefetch cache directory.
- `<pkg>.lintian-overrides`: create **only** for verified false positives or unavoidable private-repo findings, with a comment explaining why each override is safe.

## Step 4: Implement `<pkg>/package.sh`

`scripts/package-debian.sh` sources `<pkg>/package.sh` after setting defaults. Configure only what the package needs:

### Declarative Variables

| Variable | Type | Default | Meaning |
| --- | --- | --- | --- |
| `PKG_NAME` | string | `<pkg>` | Binary/source package name matching `debian/control` |
| `PKG_SOURCE_DIR` | string | `<pkg>` | Upstream checkout path relative to `<pkg>/` |
| `PKG_ARCHITECTURES` | array | `(amd64 arm64)` | Supported architectures; use `(all)` for arch-independent packages |
| `PKG_REQUIRED_FILES` | array | `()` | Files relative to `<pkg>/<source-dir>/` required before building |
| `PKG_SOURCE_EXCLUDES` | array | `()` | Extra `tar --exclude` patterns beyond built-in `.git`, `debian`, `target`, `dist`, `reports`, `tests`, `.debian-cargo-home`, `.pytest_cache` |
| `PKG_BUILD_DEPS` | array | `()` | Extra Debian packages installed by `--install-deps` |
| `PKG_BUILD_TOOLS` | array | `()` | Extra executables required on `PATH` before build |
| `PKG_CACHE_MOUNT_REL` | string | `''` | Optional symlink path inside `$source_dir` mounted to `$cache_dir` (for example, `.debian-cargo-home`) |
| `PKG_LOCKFILES` | array | `()` | Files relative to upstream dir verified byte-identical after build via `cmp` |
| `PKG_PROFILES` | array | `()` | Allowed `--profile` values (leave empty if no profiles) |
| `PKG_DEFAULT_PROFILE` | string | `''` | Default profile when `PKG_PROFILES` is non-empty |
| `PKG_PROFILE_ENV_VAR` | string | `''` | Env var exported to `debian/rules` for the active profile |
| `PKG_AMD64_MARCH` | string | `x86-64-v3` | Default `amd64` target microarchitecture (set to `baseline` or another target to override per package) |
| `PKG_ARM64_MARCH` | string | `armv8.2-a+crypto` | Default `arm64` target microarchitecture (set to `baseline` or another target to override per package) |
| `PKG_DEFAULT_ORIGIN` | string | `Debian Packages` | Default APT repo `Origin` on new repo init |
| `PKG_DEFAULT_LABEL` | string | `Debian Packages` | Default APT repo `Label` on new repo init |

### Optional Lifecycle Hooks

Hooks execute inside `scripts/package-debian.sh` with access to `repo_root`, `pkg_dir`, `upstream_dir`, `source_dir`, `work_dir`, `cache_dir`, `architecture`, `artifact_arch`, `version`, `jobs`, `march`, `profile`, `skip_fetch`, and `missing`:

1. `pkg_check_missing_tools_hint`: Prints extra install hints to stderr when tools are missing (for example, `rustup` commands when Debian's `rustc` is intentionally excluded).
2. `pkg_check_toolchain`: Validates compiler versions and native host targets before staging source.
3. `pkg_prepare_build`: Runs inside `$source_dir` right before `dpkg-buildpackage`. Fetches dependencies when `[[ "$skip_fetch" == false ]]` and exports offline/build env vars.

Do not add extra post-build smoke tests; execute the upstream project's official test suite offline via `override_dh_auto_test` in `<pkg>/debian/rules`.

Reference implementations:
- Flexible Debian `rustc` or `rustup` Rust package: [podlet/package.sh](../podlet/package.sh)
- Pinned `rustup` + custom profile Rust package: [pnpm/package.sh](../pnpm/package.sh)

## Step 5: Document Package Notes and Add Tests

1. Update `<pkg>/docs/debian-packaging.md` with only package-specific details (toolchain provisioning, build flags/profiles, official `override_dh_auto_test` scope, runtime `Recommends`/`Suggests`, and Lintian override rationale). Link to `../../docs/debian-packaging.md` for all shared build, APT repo, upload, and client instructions.
2. Add metadata assertions and isolated workflow tests for `<pkg>` in `tests/test_debian_workflow.py`.
3. Run static and automated checks:
   ```sh
   bash -n scripts/*.sh <pkg>/package.sh;
   shellcheck scripts/*.sh <pkg>/package.sh;
   .venv/bin/pytest -q tests/;
   ```
4. On native Debian 13 (`amd64` and `arm64`, or once for `Architecture: all`):
   ```sh
   bash scripts/package-debian.sh \
     --package <pkg> \
     --action build \
     --username 'Your Name' \
     --email 'you@example.com' \
     --no-sign-build;
   ```
   Review Lintian output, then verify `sudo apt-get install ./dist/<pkg>/<version>/<arch>/<pkg>_*.deb`, run the binary, and `sudo apt-get remove <pkg>` on a disposable Debian 13 machine.
