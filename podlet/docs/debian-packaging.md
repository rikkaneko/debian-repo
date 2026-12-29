# Debian 13 Packaging Notes: podlet

Package-specific notes for `podlet` (managed definitions in `podlet/debian/` and `podlet/package.sh`; untouched upstream submodule in `podlet/podlet/`).
For shared Debian 13 build commands, CLI options, APT repository management, `rsync`/S3 upload, and client setup, see [docs/debian-packaging.md](../../docs/debian-packaging.md).

## Toolchain Requirements

Podlet requires Rust `>= 1.85`. You can build with either:
- **Debian 13's system Rust packages** (`cargo` / `rustc` 1.85.1), or
- **A `rustup` / local Rust `>= 1.85` toolchain on `PATH`** (either Debian's APT `rustup` package or user-space `~/.cargo/bin`).

`podlet/debian/control` intentionally omits `cargo` and `rustc` from `Build-Depends:` and `podlet/debian/rules` defines `DEB_HOST_RUST_TYPE` inline (avoiding `/usr/share/rustc/architecture.mk`) so `dpkg-buildpackage` works cleanly with any Rust `>= 1.85` toolchain. Passing `--install-deps` to `scripts/package-debian.sh --package podlet` installs `jq` plus Debian's `cargo`/`rustc` only when `cargo` or `rustc` is absent from `PATH`, avoiding APT conflicts with an existing `rustup` installation.

Preserve `Cargo.lock` and do not use `cargo update` or `--ignore-rust-version` if a future upstream update raises the Rust requirement; resolve the toolchain requirement explicitly instead.

## Build Commands

```sh
export GPG_TTY="$(tty)";
bash scripts/package-debian.sh \
  --package podlet \
  --username 'Your Name' \
  --email 'you@example.com' \
  --gpg-sign-key 'YOUR_FULL_PRIMARY_KEY_FINGERPRINT' \
  --repo-dir /srv/debian-repository;
```

- **Build and tests:** `podlet/debian/rules` defaults to `DEBREPO_MARCH=x86-64-v3` on `amd64` (`-C target-cpu=x86-64-v3`) and `DEBREPO_MARCH=armv8.2-a+crypto` on `arm64` (`-C target-feature=+lse,+rdm,+dpb,+aes,+sha2`), overridable via `--march` / `DEBREPO_MARCH` (for example, `--march baseline`) or `PKG_AMD64_MARCH` / `PKG_ARM64_MARCH` in `podlet/package.sh`. It enables full debug info (`CARGO_PROFILE_RELEASE_DEBUG=2`, `CARGO_PROFILE_RELEASE_STRIP=none`) so debhelper strips the binary and emits a separate `podlet-dbgsym` package (import only the main `podlet` `.deb` into APT). Tests run offline via `cargo test --release --locked --offline`.

## Package Metadata and Smoke Verification

- **Installed files:** `/usr/bin/podlet`, `/usr/share/doc/podlet/README.md`, and upstream `CHANGELOG.md` via `dh_installchangelogs`.
- **Runtime metadata:** Shared libraries calculated via `${shlibs:Depends}`; `Recommends: podman` (needed for inspecting live objects; command and Compose conversion work without Podman).
- **Extracted-binary smoke check (`pkg_smoke_test` in `podlet/package.sh`):**
  - Verifies `podlet --version` matches the upstream crate version reported by `cargo metadata --locked --offline --no-deps`.
  - Runs `podlet --skip-services-check --podman-version 5.4 podman run quay.io/podman/hello` (Debian 13 ships Podman 5.4.2) and confirms the generated Quadlet contains `[Container]` and `Image=quay.io/podman/hello`.
