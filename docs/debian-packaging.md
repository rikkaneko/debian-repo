# Central Debian 13 Packaging and APT Repository Guide

Build all managed packages on **native Debian 13 (Trixie)** (`amd64` and `arm64`) using externalized `<pkg>/debian/` definitions, declarative `<pkg>/package.sh` manifests, debhelper, and `dpkg-buildpackage`. Compiled packages target **`x86-64-v3`** (`amd64`) and **`armv8.2-a+crypto`** (`arm64`) by default, with explicit per-package and per-build override support. Upstream git submodules remain untouched. Import verified main `.deb` files into a single shared signed `reprepro` repository and serve only its `public/` directory over HTTPS.

## Repository Layout

```text
debian-repo/
  scripts/
    package-debian.sh       # Build, verify, and optionally import any managed package
    update-apt-repo.sh      # Initialize, import into, and upload the shared APT repository
    init-package.sh         # Scaffold a new package using official dh_make
  docs/
    debian-packaging.md     # This guide (shared build, repo, upload, client setup)
    new-package-guideline.md # Playbook for adding future packages (LLM-oriented)
  <pkg>/
    package.sh              # Package manifest and lifecycle hooks
    debian/                 # Debian packaging definitions managed by this repo
    docs/debian-packaging.md # Package-specific build/toolchain/smoke notes
    <source-dir>/           # Upstream git submodule (never modified)
```

Generated outputs (`dist/`), prefetch caches (`.cache/`), and local test virtual environments (`.venv/`) stay out of Git and out of upstream submodules.

## Shared Dependencies

| Purpose | Debian 13 packages |
| --- | --- |
| Core build and packaging | `build-essential debhelper dpkg-dev binutils ca-certificates` |
| Changelog and verification | `devscripts lintian` |
| Repository management | `reprepro gnupg gpgv dpkg-dev` |
| Repository upload | `reprepro gpgv` plus `rsync` 3+ and `openssh-client`, or AWS CLI **v2** |
| New package scaffolding | `dh-make devscripts debhelper dpkg-dev licensecheck` |
| Automated script tests | `python3` with `pytest`; `shellcheck` for static shell linting |
| APT clients | `apt ca-certificates`; `curl gnupg` for key verification |

Per-package build dependencies and custom toolchains are declared in `<pkg>/package.sh` and documented in `<pkg>/docs/debian-packaging.md`.

## Automate Package Builds with `scripts/package-debian.sh`

[`scripts/package-debian.sh`](../scripts/package-debian.sh) reads `<pkg>/package.sh`, copies `<pkg>/<source-dir>/` into a temporary build tree (excluding `.git`, any upstream `debian/`, and local caches), overlays `<pkg>/debian/`, updates `Maintainer` and `debian/changelog` only inside that temporary copy, runs optional package toolchain checks and prefetch hooks, builds and tests offline via `dpkg-buildpackage`, verifies lockfile immutability, `.deb` metadata, Lintian, `dscverify`/`gpgv`, and extracted-binary smoke checks, stages verified artifacts atomically, and optionally imports into a local signed APT repository.

Run on native Debian 13 `amd64` or `arm64`:

```sh
export GPG_TTY="$(tty)";
bash scripts/package-debian.sh \
  --package pnpm \
  --username 'Your Name' \
  --email 'you@example.com' \
  --gpg-sign-key 'YOUR_FULL_PRIMARY_KEY_FINGERPRINT' \
  --repo-dir /srv/debian-repository;
```

| Option | Environment variable | Default / meaning |
| --- | --- | --- |
| `--package NAME` | `DEBREPO_PACKAGE` | Required; managed package directory name |
| `--action build\|repo\|all` | `DEBREPO_ACTION` | `all`; build only, import existing binaries, or build then import |
| `--username NAME` | `DEBREPO_USERNAME`, fallback `DEBFULLNAME` | Required for `build`/`all`; maintainer full name |
| `--email ADDRESS` | `DEBREPO_EMAIL`, fallback `DEBEMAIL` | Required for `build`/`all` |
| `--gpg-sign-key FPR` | `DEBREPO_GPG_SIGN_KEY`, fallback `DEB_SIGN_KEYID` | Required except for unsigned `build`-only; full 40/64-hex fingerprint |
| `--override-signing-key` | `DEBREPO_OVERRIDE_SIGNING_KEY` | `false`; allow `repo`/`all` import to rotate `SignWith` in `conf/distributions` |
| `--version VERSION` | `DEBREPO_VERSION` | Build: `<pkg>/debian/changelog`; repo: infer from supplied `.deb`s or enforce match |
| `--output-dir DIR` | `DEBREPO_OUTPUT_DIR` | `REPO_ROOT/dist/<pkg>` |
| `--repo-dir DIR` | `DEBREPO_REPO_DIR` | `REPO_ROOT/dist/apt`; serve only `public/` |
| `--cache-dir DIR` | `DEBREPO_CACHE_DIR` | `REPO_ROOT/.cache/<pkg>` |
| `--origin TEXT` | `DEBREPO_ORIGIN` | Package default or `Debian Packages`; used only when initializing a new repo |
| `--label TEXT` | `DEBREPO_LABEL` | Package default or `Debian Packages`; used only when initializing a new repo |
| `--amd64-package FILE` | `DEBREPO_AMD64_PACKAGE` | Existing main `amd64` `.deb` for `repo`/`all` |
| `--arm64-package FILE` | `DEBREPO_ARM64_PACKAGE` | Existing main `arm64` `.deb` for `repo`/`all` |
| `--all-package FILE` | `DEBREPO_ALL_PACKAGE` | Existing main `Architecture: all` `.deb` for `repo`/`all` |
| `--jobs NUMBER` | `DEBREPO_JOBS` | Processor count (`nproc`); passed via `DEB_BUILD_OPTIONS=parallel=N` |
| `--march TARGET` | `DEBREPO_MARCH` | Target microarchitecture (default: `x86-64-v3` on `amd64`, `armv8.2-a+crypto` on `arm64`; `baseline` resets to Debian baseline) |
| `--profile PROFILE` | `DEBREPO_PROFILE` | Package-defined profile when `PKG_PROFILES` is configured |
| `--install-deps` | `DEBREPO_INSTALL_DEPS` | `false`; explicitly permit `apt-get update/install` |
| `--skip-fetch` | `DEBREPO_SKIP_FETCH` | `false`; reuse existing prefetch cache without network fetch |
| `--no-sign-build` | `DEBREPO_NO_SIGN_BUILD` | `false`; unsigned build metadata; repository signing remains mandatory |
| `--ci` | `DEBREPO_CI`, fallback `CI` | `false`; enforce `sudo -n` and noninteractive GPG (`--pinentry-mode error`) |
| *(env only)* | `TMPDIR` | `/tmp`; base directory for the temporary build copy (`<pkg>-workflow.*`); set to a larger filesystem (for example, `/var/tmp`) when `/tmp` is a small `tmpfs` |
| *(env only)* | `GNUPGHOME` | Optional GPG keyring directory containing the signing key |
| `--help` | N/A | Print usage without side effects |

CLI arguments always override environment variables. Boolean environment variables accept `true`/`false` or `1`/`0`. Relative paths resolve from the caller's working directory. `--action repo` does not require the upstream submodule to be checked out.

Target microarchitecture precedence for compiled packages is: `--march` CLI flag > `DEBREPO_MARCH` env > `PKG_AMD64_MARCH` / `PKG_ARM64_MARCH` in `<pkg>/package.sh` > repository defaults (`x86-64-v3` on `amd64`, `armv8.2-a+crypto` on `arm64`). Pass `--march baseline` (or a lower target such as `--march x86-64-v2` or `--march armv8-a`) if older hardware must be supported. Built binaries require matching CPU extensions at both build/test and runtime.

### CI Split Pattern (Unsigned Builders + Dedicated Signer)

On each native Debian 13 builder (`amd64` and `arm64`):

```sh
export DEBREPO_PACKAGE=pnpm;
export DEBREPO_ACTION=build;
export DEBREPO_USERNAME='CI Packager';
export DEBREPO_EMAIL='packages@example.com';
export DEBREPO_NO_SIGN_BUILD=true;
export DEBREPO_CI=true;
bash scripts/package-debian.sh;
```

Collect the verified main `.deb` files from `dist/<pkg>/<version>/<arch>/` as CI artifacts. On the repository signing host:

```sh
export DEBREPO_PACKAGE=pnpm;
export DEBREPO_ACTION=repo;
export DEBREPO_GPG_SIGN_KEY='YOUR_FULL_PRIMARY_KEY_FINGERPRINT';
export DEBREPO_AMD64_PACKAGE='/artifacts/amd64/pnpm_12.30.1-1_amd64.deb';
export DEBREPO_ARM64_PACKAGE='/artifacts/arm64/pnpm_12.30.1-1_arm64.deb';
export DEBREPO_REPO_DIR='/srv/debian-repository';
export DEBREPO_CI=true;
bash scripts/package-debian.sh;
```

Failures remove temporary directories and release locks while preserving caches and previously verified artifacts. An uncatchable interruption can leave `.<arch>.lock` under `OUTPUT_DIR/VERSION/`; remove it with `rmdir` only after confirming no build is running.

The manual steps below remain available when you want to invoke Debian packaging, signing, and repository tools directly.

## Manual Build and Packaging on Each Architecture

Run on native Debian 13 (`amd64` and `arm64`) using the **same source revision and package version** on both builders. Install the core packaging tools plus any package-specific build dependencies or toolchain listed in `<pkg>/docs/debian-packaging.md`:

```sh
sudo apt-get update;
sudo apt-get install --no-install-recommends build-essential debhelper dpkg-dev binutils ca-certificates devscripts;
```

Stage a temporary build copy outside Git so `<pkg>/<source-dir>/` and `<pkg>/debian/` stay clean, excluding `.git` and any upstream `debian/`, then overlay `<pkg>/debian/`:

```sh
pkg='podlet';
source_dir='podlet';
work_dir="$(mktemp -d)";
tar -C "$pkg/$source_dir" --exclude=./.git --exclude=./debian -cf - . | tar -C "$work_dir" -xf -;
cp -a "$pkg/debian" "$work_dir/debian";
cd "$work_dir";
```

`<pkg>/debian/control` holds the package maintainer identity and `<pkg>/debian/changelog` supplies the Debian version. To update the maintainer or release entry for your repository (or edit `<pkg>/debian/` directly before staging):

```sh
export DEBFULLNAME='Your Name';
export DEBEMAIL='you@example.com';
dch --release --distribution trixie;
```

Perform any network-enabled dependency prefetch step required by the package, then build offline as an ordinary user. For Cargo-based packages (`pnpm`, `podlet`):

```sh
export CARGO_HOME="$PWD/.debian-cargo-home";
rust_target="$(rustc -vV | sed -n 's/^host: //p')";
CARGO_NET_OFFLINE=false cargo fetch --locked --target "$rust_target";
dpkg-buildpackage --build=binary --no-sign;
```

For non-Cargo packages, run the package's documented prefetch command (if any) from `<pkg>/docs/debian-packaging.md` before `dpkg-buildpackage --build=binary --no-sign`. Repeat prefetch whenever the lockfile, target, or compiler changes. Package `debian/rules` files enforce offline builds, default to `DEBREPO_MARCH=x86-64-v3` (`amd64`) and `DEBREPO_MARCH=armv8.2-a+crypto` (`arm64`), and preserve prefetch caches across `dh_clean`. To override the target microarchitecture during a manual build, export `DEBREPO_MARCH` (for example, `DEBREPO_MARCH=baseline dpkg-buildpackage --build=binary --no-sign;`, or set `DEBREPO_RUSTFLAGS` for custom Rust flags).

[`dpkg-buildpackage`](https://manpages.debian.org/trixie/dpkg-dev/dpkg-buildpackage.1.en.html) runs package tests through debhelper and writes artifacts to the **parent directory** of the build tree:

```text
../<pkg>_<version>_amd64.deb
../<pkg>_<version>_arm64.deb
```

Each native build also produces `.changes` and `.buildinfo` files, and may emit a separate `<pkg>-dbgsym` package depending on the package's build profile; import only the main `<pkg>` `.deb` into the APT repository. Use `DEB_BUILD_OPTIONS=nocheck` only when deliberately skipping tests, and record that skip.

Native tools can overwrite existing local output files, but published versions must remain immutable. Increment the Debian revision whenever publishing changed packaging or contents:

```sh
dch --newversion '<upstream-version>-2' --distribution trixie 'Update Debian packaging.';
dpkg-buildpackage --build=binary --no-sign;
```

This is a binary-package workflow for a private APT repository preserving upstream lockfiles. The `3.0 (quilt)` source format declaration is conventional packaging metadata; this workflow does not prepare an upstream orig tarball or a Debian `dh-cargo` source package. Keep the corresponding upstream source and license notices available to recipients.

## Sign the Build Metadata

Use an existing GPG key with signing capability to sign the build's `.changes` and `.buildinfo` files. GPG uses your current keyring (`GNUPGHOME` if set) and `gpg-agent`/pinentry for passphrases.

### Sign During the Build

After prefetching dependencies inside the staged build directory, replace `--no-sign` with `--sign-backend=gpg` (`--force-sign` also signs when `debian/changelog` still says `UNRELEASED`):

```sh
sudo apt-get install --no-install-recommends gnupg devscripts;
gpg --list-secret-keys --keyid-format long --with-fingerprint;
export GPG_TTY="$(tty)";
signing_key='YOUR_FULL_PRIMARY_KEY_FINGERPRINT';

dpkg-buildpackage --build=binary --sign-backend=gpg --sign-key="$signing_key" --force-sign;
```

### Sign Existing Build Output Afterward

Alternatively, build with `--no-sign` and sign the artifacts afterward (on the builder or a separate signing machine, keeping `.changes` and its referenced `.buildinfo` together):

```sh
architecture="$(dpkg --print-architecture)";
version="$(dpkg-parsechangelog --show-field Version)";
debsign -k"$signing_key" "../${pkg}_${version#*:}_${architecture}.changes";
```

Use the **builder's architecture** in the filename if signing on a different architecture. [`debsign`](https://manpages.debian.org/trixie/devscripts/debsign.1.en.html) signs both `.buildinfo` and `.changes` and updates checksums in `.changes`. Verify both signatures:

```sh
gpg --verify "../${pkg}_${version#*:}_${architecture}.changes";
gpg --verify "../${pkg}_${version#*:}_${architecture}.buildinfo";
```

This signs build metadata rather than embedding a signature inside each `.deb`. APT authenticates client downloads through the repository's signed `InRelease` and `Release.gpg` files. You may reuse the same key or keep builders unsigned and sign only on the repository host. Keep private keys outside Git and outside `public/`.

## Verify Built Packages Manually on Debian 13

Inspect package metadata, file layout, Lintian diagnostics, and extracted binary behavior before importing:

```sh
sudo apt-get install --no-install-recommends lintian;
architecture="$(dpkg --print-architecture)";
version="$(dpkg-parsechangelog --show-field Version)";
package="$PWD/../${pkg}_${version#*:}_${architecture}.deb";

dpkg-deb --info "$package";
dpkg-deb --contents "$package";
lintian "../${pkg}_${version#*:}_${architecture}.changes";

scratch="$(mktemp -d)";
dpkg-deb --extract "$package" "$scratch";
# Run the package-specific offline smoke check from <pkg>/docs/debian-packaging.md against "$scratch".
rm -rf "$scratch";
```

Verify installation and removal on a disposable native Debian 13 machine of **each target architecture**:

```sh
sudo apt-get install "$package";
# Run package CLI checks documented in <pkg>/docs/debian-packaging.md.
sudo apt-get remove "$pkg";
```

## Manage the Shared APT Repository with `scripts/update-apt-repo.sh`

Use one shared directory (for example, `/srv/debian-repository`) for all Debian 13 packages managed by this repository. Use separate repository roots and S3 prefixes (`debian/`, `ubuntu/`, `fedora/`) for other distributions.

### Initialize a New Repository

```sh
sudo apt-get install --no-install-recommends reprepro gnupg gpgv dpkg-dev;
sudo install -d -o "$(id -un)" -g "$(id -gn)" /srv/debian-repository;
export GPG_TTY="$(tty)";
signing_key='YOUR_FULL_PRIMARY_KEY_FINGERPRINT';

bash scripts/update-apt-repo.sh init \
  --repo-dir /srv/debian-repository \
  --signing-key "$signing_key" \
  --origin 'Example Operations' \
  --label 'Example Debian Packages' \
  --description 'Private Debian 13 package repository';
```

Initialization refuses to overwrite existing `conf/distributions`, `db/`, or `public/`. It creates `conf/` and `db/` with mode `0700`, writes `trixie`/`main` for `amd64 arm64`, proves the private key can sign, exports `public/archive-keyring.gpg`, and signs the initial empty metadata.

#### Manual Initialization with `reprepro`

For a new repository without using the helper script, create the private state and public directories:

```sh
repo_dir='/srv/debian-repository';
signing_key='YOUR_FULL_PRIMARY_KEY_FINGERPRINT';
umask 022;
install -d -m700 "$repo_dir/conf" "$repo_dir/db";
install -d -m755 "$repo_dir/public";
```

Create `$repo_dir/conf/distributions` (do not overwrite an existing configuration):

```text
Origin: Example Operations
Label: Example Debian Packages
Suite: trixie
Codename: trixie
Architectures: amd64 arm64
Components: main
Description: Packages for Debian 13
SignWith: YOUR_FULL_PRIMARY_KEY_FINGERPRINT
DebIndices: Packages Release . .gz
```

Export the public signing key, generate the initial signed metadata, and verify the signatures:

```sh
gpg --batch --export-options export-minimal --export "$signing_key" \
  > "$repo_dir/public/archive-keyring.gpg";
test -s "$repo_dir/public/archive-keyring.gpg";

reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" export trixie;
gpgv --keyring "$repo_dir/public/archive-keyring.gpg" \
  "$repo_dir/public/dists/trixie/InRelease";
gpgv --keyring "$repo_dir/public/archive-keyring.gpg" \
  "$repo_dir/public/dists/trixie/Release.gpg" \
  "$repo_dir/public/dists/trixie/Release";
```

### Import Packages

```sh
bash scripts/update-apt-repo.sh import \
  --repo-dir /srv/debian-repository -- \
  /srv/debian-incoming/podlet_0.3.2-1_amd64.deb \
  /srv/debian-incoming/podlet_0.3.2-1_arm64.deb;
```

Import rules:
- Accepts one or two `.deb` files per batch (`amd64`/`arm64`), or one standalone `Architecture: all` `.deb`.
- All `.deb` files in a batch must have the same `Package` name and identical `Version`. Pass `--package NAME` to enforce a specific package name.
- By default, `import` reads and normalizes `SignWith` from `conf/distributions` (trimming whitespace, removing `0x`, uppercasing hex). Pass `--signing-key FPR` to assert the expected key, or add `--override-signing-key` to rotate `SignWith` safely after preflight signing and package import succeed.
- Retains older pool files (`--keepunreferencedfiles`) and exports signed indexes once per batch.
- Uses a single repository-wide lock `.apt-repo-update.lock` across all packages to prevent concurrent mutations.

#### Manual Import with `reprepro`

Transfer built `.deb` files to an incoming directory outside `public/`, verify `Package`, `Version`, and `Architecture` with `dpkg-deb --field FILE Package Version Architecture`, then import without exporting intermediate indexes and export once:

```sh
reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" \
  --keepunreferencedfiles --export=never --component main \
  includedeb trixie \
  /srv/debian-incoming/<pkg>_<version>_amd64.deb \
  /srv/debian-incoming/<pkg>_<version>_arm64.deb;

reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" export trixie;
reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" list trixie;
reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" check trixie;
reprepro --basedir "$repo_dir" --outdir "$repo_dir/public" checkpool;
```

Do not run manual `reprepro` commands concurrently with `scripts/update-apt-repo.sh` or `scripts/package-debian.sh`. Re-verify `InRelease` and `Release.gpg` with `gpgv` after exporting.

### Recovery

A failed import or export is not transactional. Resolve the root cause, rerun `import`, or regenerate metadata explicitly:

```sh
reprepro --basedir /srv/debian-repository --outdir /srv/debian-repository/public export trixie;
```

After an uncatchable interruption, verify no process is active before removing `.apt-repo-update.lock` with `rmdir` or abandoned `.apt-repo-update.*` / `.apt-repo-upload.*` directories.

## Directory Layout and HTTPS Hosting

```text
/srv/debian-repository/
  conf/distributions
  db/
  public/
    archive-keyring.gpg
    dists/trixie/
      InRelease
      Release
      Release.gpg
      main/binary-amd64/Packages
      main/binary-amd64/Packages.gz
      main/binary-arm64/Packages
      main/binary-arm64/Packages.gz
    pool/main/p/
      pnpm/pnpm_12.30.1-1_amd64.deb
      podlet/podlet_0.3.2-1_amd64.deb
```

Configure HTTPS hosting so `https://repo.example.com/debian/` serves **only** `/srv/debian-repository/public/`. Keep `conf/`, `db/`, incoming `.deb` files, and GPG private keys outside the document root.

## Upload the Repository

Publication is always explicit via `scripts/update-apt-repo.sh upload`. It requires the local managed `conf/`, `db/`, and `public/` tree, needs only the exported public key (no private signing key), rejects symlinks/special files, freezes a temporary snapshot, verifies `InRelease`, `Release.gpg`, and every SHA256 index digest, and transfers files in safe order:

1. `pool/` packages
2. `archive-keyring.gpg`
3. Mutable `dists/` indexes (without top-level release files)
4. `Release`, `Release.gpg`, and **`InRelease` last**

Remote files are never deleted, and no bucket policies, ACLs, or client configs are altered.

| Argument | Environment variable | Meaning |
| --- | --- | --- |
| `--repo-dir DIR` | `DEBREPO_REPO_DIR` | Existing managed repository |
| `--upload-method rsync\|s3` | `DEBREPO_UPLOAD_METHOD` | Required transport (`rsync` 3+ or AWS CLI v2) |
| `--destination DEST` | `DEBREPO_UPLOAD_DESTINATION` | SSH `HOST:/abs/path/` or `s3://BUCKET[/PREFIX]/` |
| `--dry-run` | `DEBREPO_UPLOAD_DRY_RUN` | Default `false`; verify locally and simulate transfer |
| `--aws-profile NAME` | `DEBREPO_AWS_PROFILE` | Optional AWS profile override |
| `--aws-region REGION` | `DEBREPO_AWS_REGION` | Optional AWS region override |
| `--s3-endpoint-url URL` | `DEBREPO_S3_ENDPOINT_URL` | Optional HTTP(S) S3-compatible endpoint |

```sh
# rsync over SSH (dry run first)
bash scripts/update-apt-repo.sh upload \
  --repo-dir /srv/debian-repository \
  --upload-method rsync \
  --destination 'repo-owner@apt-host:/srv/www/debian/' \
  --dry-run;

# AWS CLI v2 S3 / S3-compatible storage
bash scripts/update-apt-repo.sh upload \
  --repo-dir /srv/debian-repository \
  --upload-method s3 \
  --destination 's3://my-linux-packages/debian/' \
  --aws-profile packages \
  --aws-region us-east-1 \
  --dry-run;
```

## Configure Debian 13 Clients

Download and verify the signing key fingerprint through your trusted administrative channel before installing it:

```sh
sudo apt-get install --no-install-recommends ca-certificates curl gnupg;
curl --fail --show-error --location https://repo.example.com/debian/archive-keyring.gpg \
  --output /tmp/archive-keyring.gpg;
gpg --show-keys --with-fingerprint /tmp/archive-keyring.gpg;
# Compare the full primary fingerprint with your trusted expected value before continuing.
sudo install -d -m755 /etc/apt/keyrings;
sudo install -m644 /tmp/archive-keyring.gpg /etc/apt/keyrings/archive-keyring.gpg;
```

Create `/etc/apt/sources.list.d/private-debian-repo.sources`:

```text
Types: deb
URIs: https://repo.example.com/debian/
Suites: trixie
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/archive-keyring.gpg
```

Install or upgrade managed packages:

```sh
sudo apt-get update;
sudo apt-get install pnpm podlet;
```

## Verification and Troubleshooting

Run local syntax and isolated fake-tool unit tests from repository root:

```sh
bash -n scripts/package-debian.sh scripts/update-apt-repo.sh scripts/init-package.sh */package.sh;
shellcheck scripts/package-debian.sh scripts/update-apt-repo.sh scripts/init-package.sh */package.sh;
.venv/bin/pytest -q tests/;
```

The fake-tool tests validate script contracts and orchestration without installing system packages, using real private keys, or contacting remote hosts. Always execute real native Debian 13 builds, Lintian review, signature checks, and disposable install/remove checks before publishing.

| Symptom | Check |
| --- | --- |
| Non-Debian host rejected | Builds require native Debian 13 (`ID=debian`, `VERSION_ID=13`) on `amd64` or `arm64`. |
| Offline build cannot find dependencies | Run without `--skip-fetch` once to populate `.cache/<pkg>` before offline builds. |
| Lockfile drift check fails | Ensure upstream build does not rewrite lockfiles during offline builds; never mutate the submodule. |
| Artifact directory already exists | Increment `<pkg>/debian/changelog` (or pass a new `--version`); published versions must remain immutable. |
| Signing key unavailable or rejected | Verify `GNUPGHOME`, full primary fingerprint, `GPG_TTY`, and agent/pinentry availability. |
| Import rejected for mismatched SignWith | Omit `--signing-key` to reuse `conf/distributions`, or pass `--signing-key` with `--override-signing-key` to rotate. |
| Stale lock after crash | Confirm no workflow/upload is running, then remove `.apt-repo-update.lock` or `.<arch>.lock` with `rmdir`. |
