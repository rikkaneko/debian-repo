# Central Debian Package Repository

Central Debian 13 (Trixie) packaging workspace, build orchestration, signed APT repository automation, and onboarding tooling for multiple upstream packages. Packaging definitions (`<pkg>/debian/`), package manifests (`<pkg>/package.sh`), and package notes (`<pkg>/docs/`) are managed in this repository while upstream source repositories stay clean as git submodules.

## Features

- Externalized Debian packaging definitions (`<pkg>/debian/`) overlaid at build time without modifying upstream submodules.
- Unified native Debian 13 build, verification, and local APT import orchestrator (`scripts/package-debian.sh`) targeting `x86-64-v3` (`amd64`) and `armv8.2-a+crypto` (`arm64`) by default with per-package and per-build override support (`--march` / `DEBREPO_MARCH`).
- Shared multi-package APT repository manager (`scripts/update-apt-repo.sh`) supporting `init`, `import` (with `SignWith` normalization and rotation), and verified phased `upload` over `rsync`/SSH or AWS CLI v2 (`s3`).
- Official `dh_make`-backed package scaffolder (`scripts/init-package.sh`) and LLM-oriented onboarding guideline (`docs/new-package-guideline.md`) for adding new packages.
- Isolated `pytest` test suite (`tests/`) validating script contracts, metadata, signing, upload ordering, and scaffolding without mutating the host system.

## Installation and Environment Configuration

### Clone with Submodules

```sh
git clone --recurse-submodules <repo-url> debian-repo;
cd debian-repo;
```

### Debian 13 Build and Repository Prerequisites

Run package builds natively on Debian 13 (Trixie) `amd64` or `arm64`. Install base packaging and repository tools explicitly (or pass `--install-deps` to `scripts/package-debian.sh`):

```sh
sudo apt-get update;
sudo apt-get install --no-install-recommends \
  build-essential debhelper dpkg-dev binutils ca-certificates \
  devscripts lintian gnupg gpgv reprepro dh-make licensecheck;
```

Additional per-package toolchains (for example, `rustup` toolchain `1.100.1` for `pnpm`) are documented in each package's `docs/debian-packaging.md`.

### Common Environment Variables

| Variable | Purpose |
| --- | --- |
| `DEBREPO_PACKAGE` | Managed package directory name (for example, `pnpm` or `podlet`) |
| `DEBREPO_USERNAME` / `DEBFULLNAME` | Debian maintainer full name |
| `DEBREPO_EMAIL` / `DEBEMAIL` | Debian maintainer email address |
| `DEBREPO_GPG_SIGN_KEY` / `DEB_SIGN_KEYID` | Full 40- or 64-hex primary GPG key fingerprint |
| `DEBREPO_REPO_DIR` | Local managed `reprepro` directory (default: `dist/apt`) |
| `DEBREPO_OUTPUT_DIR` | Verified build artifact output directory (default: `dist/<pkg>`) |
| `DEBREPO_CACHE_DIR` | Reusable prefetch cache directory (default: `.cache/<pkg>`) |
| `DEBREPO_MARCH` | Target microarchitecture override (default: `x86-64-v3` on `amd64`, `armv8.2-a+crypto` on `arm64`; `baseline` resets) |
| `TMPDIR` | Base directory for temporary build and scaffolding workspaces (default: `/tmp`; set to e.g. `/var/tmp` when `/tmp` is a small `tmpfs`) |
| `GNUPGHOME` | Optional GPG keyring directory containing the signing key |

### Local Test Environment

```sh
uv venv --managed-python --seed;
.venv/bin/pip install pytest;
.venv/bin/pytest -q tests/;
```

## Usage Examples

### Build and Import a Package

```sh
export GPG_TTY="$(tty)";
bash scripts/package-debian.sh \
  --package podlet \
  --username 'Your Name' \
  --email 'you@example.com' \
  --gpg-sign-key 'YOUR_FULL_PRIMARY_KEY_FINGERPRINT' \
  --repo-dir /srv/debian-repository;
```

### Build Unsigned on CI (Per Architecture)

```sh
bash scripts/package-debian.sh \
  --package pnpm \
  --action build \
  --username 'CI Packager' \
  --email 'packages@example.com' \
  --no-sign-build \
  --ci;
```

### Import Multi-Arch Packages and Upload to S3

```sh
bash scripts/update-apt-repo.sh import \
  --repo-dir /srv/debian-repository -- \
  /srv/debian-incoming/pnpm_12.30.1-1_amd64.deb \
  /srv/debian-incoming/pnpm_12.30.1-1_arm64.deb;

bash scripts/update-apt-repo.sh upload \
  --repo-dir /srv/debian-repository \
  --upload-method s3 \
  --destination 's3://my-linux-packages/debian/' \
  --dry-run;
```

### Scaffold a New Package Definition

```sh
bash scripts/init-package.sh \
  --package nodejs \
  --source-dir node \
  --version 22.14.0 \
  --license mit \
  --build-system autotools;
```

## Documentation

- [Central Debian 13 Packaging and APT Repository Guide](docs/debian-packaging.md)
- [New Package Onboarding Guideline (LLM and Maintainer Playbook)](docs/new-package-guideline.md)
- [pnpm Package Notes](pnpm/docs/debian-packaging.md)
- [podlet Package Notes](podlet/docs/debian-packaging.md)

## License

Packaging scripts, definitions, and documentation in this repository are maintained under MIT unless noted otherwise in individual `<pkg>/debian/copyright` files. Each upstream package submodule retains its own upstream license.
