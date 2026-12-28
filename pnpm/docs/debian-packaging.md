# Debian 13 Packaging Notes: pnpm

Package-specific notes for `pnpm` (managed definitions in `pnpm/debian/` and `pnpm/package.sh`; untouched upstream submodule in `pnpm/pnpm/`).
For shared Debian 13 build commands, CLI options, APT repository management, `rsync`/S3 upload, and client setup, see [docs/debian-packaging.md](../../docs/debian-packaging.md).

## Toolchain Requirements

Debian 13 ships Rust 1.85.1, which is older than the Rust `1.100.1` toolchain pinned in `pnpm/pnpm/rust-toolchain.toml`. Provision the pinned toolchain via Debian's `rustup` package (or place an official Rust `1.100.1` toolchain first on `PATH`) before building:

```sh
sudo apt-get update;
sudo apt-get install --no-install-recommends rustup cmake pkg-config git;
rustup toolchain install 1.100.1;
```

Install the default profile so all components requested by `rust-toolchain.toml` are present offline. If using `--profile minimal`, export `RUSTUP_TOOLCHAIN=1.100.1`. `scripts/package-debian.sh --package pnpm --install-deps` intentionally omits Debian's `rustc` and `cargo` packages so it does not install 1.85.1.

`cmake` and `pkg-config` are required for native C dependencies (`aws-lc-sys`, `libmimalloc-sys`, bundled `libsqlite3-sys`), and `git` supports fetching Git-patched Cargo dependencies. Neither building nor running the `pnpm` binary package requires `nodejs` or `npm`.

## Build Commands and Profiles

```sh
# Build and import with the default stripped release profile
export GPG_TTY="$(tty)";
bash scripts/package-debian.sh \
  --package pnpm \
  --username 'Your Name' \
  --email 'you@example.com' \
  --gpg-sign-key 'YOUR_FULL_PRIMARY_KEY_FINGERPRINT' \
  --repo-dir /srv/debian-repository;

# Build with debug symbols (emits pnpm-dbgsym alongside pnpm)
bash scripts/package-debian.sh \
  --package pnpm \
  --action build \
  --profile release-debug \
  --username 'Your Name' \
  --email 'you@example.com' \
  --no-sign-build;
```

- **Profiles (`--profile` / `DEBREPO_PROFILE`):**
  - `release` (default): follows `Cargo.toml`'s `[profile.release]` (`debug = false`, `strip = "symbols"`) and passes `--no-automatic-dbgsym` to `dh_strip`.
  - `release-debug`: builds with `[profile.release-debug]` (`debug = true`, `strip = false`) and emits a separate `pnpm-dbgsym` package (import only the main `pnpm` package into APT).
- **Architecture flags:** `pnpm/debian/rules` defaults to `DEBREPO_MARCH=x86-64-v3` on `amd64` (`-march=x86-64-v3` for C/C++ crates, `-C target-cpu=x86-64-v3` for Rust) and `DEBREPO_MARCH=armv8.2-a+crypto` on `arm64` (`-march=armv8.2-a+crypto` for C/C++ crates, `-C target-feature=+lse,+rdm,+dpb,+aes,+sha2` for Rust). Override per build with `--march baseline` (or another target) / `DEBREPO_MARCH`, or per package via `PKG_AMD64_MARCH` / `PKG_ARM64_MARCH` in `pnpm/package.sh` (and optionally `DEBREPO_RUSTFLAGS` for custom Rust flags).
- **Scoped build and tests:** Builds only `-p pnpm-cli --bin pnpm` and runs offline unit tests across the core `pnpm` library crates (`pnpm-lockfile`, `pnpm-package-manifest`, `pnpm-package-name`, `pnpm-workspace`, `pnpm-deps-path`, `pnpm-tarball`, `pnpm-store-dir`), avoiding `pnpr` (PolyForm Shield 1.0.0) and `libsql` dev-dependencies.

## Package Metadata, Lintian, and Smoke Verification

- **Installed files:** `/usr/bin/pnpm`, `/usr/share/doc/pnpm/README.md`, and `/usr/share/doc/pnpm/THIRD-PARTY-NOTICES.md`.
- **Runtime metadata:** Shared libraries calculated via `${shlibs:Depends}`; `Recommends: ca-certificates`; `Suggests: git`. No `nodejs` or `npm` dependency.
- **Lintian overrides (`pnpm/debian/pnpm.lintian-overrides`):** Overrides `embedded-library libyaml*`, a false positive triggered by `yaml_serde`'s pure-Rust `libyaml-rs` crate. `initial-upload-closes-no-bugs` and `no-manual-page` are expected warnings for a private CLI package.
- **Extracted-binary smoke check (`pkg_smoke_test` in `pnpm/package.sh`):**
  - Verifies `pnpm/npm/pnpm/package.json` version matches `PNPM_VERSION` in `pnpm/crates/config/src/defaults.rs`.
  - Runs the extracted binary outside the checkout directory with isolated `HOME`/XDG paths and `PNPM_CONFIG_MANAGE_PACKAGE_MANAGER_VERSIONS=false` (so root `package.json`'s `packageManager` pin cannot redirect it), verifying `--version`, `--help`, and `pnpm init --bare --no-init-package-manager`.
