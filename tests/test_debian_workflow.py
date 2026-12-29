from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple


REPO_ROOT: Path = Path(__file__).resolve().parent.parent
FINGERPRINT_A: str = "0123456789ABCDEF0123456789ABCDEF01234567"
FINGERPRINT_B: str = "FEDCBA9876543210FEDCBA9876543210FEDCBA98"


def _write_executable(path: Path, content: str) -> None:
  """Write a script file and mark it executable for isolated fake-tool shims."""
  path.write_text(content, encoding="utf-8")
  path.chmod(0o755)


def _make_fake_deb(path: Path, package: str, version: str, arch: str, maintainer: str, payload: str = "bin") -> None:
  """Create a deterministic JSON-backed fake .deb file understood by fake dpkg-deb."""
  data: Dict[str, str] = {
    "Package": package,
    "Version": version,
    "Architecture": arch,
    "Maintainer": maintainer,
    "Payload": payload,
  }
  path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")


class TestManagedDebianMetadata(unittest.TestCase):
  """Verify externalized debian/ definitions for pnpm and podlet managed by debian-repo."""

  def test_pnpm_metadata_contract(self) -> None:
    pnpm_deb: Path = REPO_ROOT / "pnpm/debian"
    self.assertEqual((pnpm_deb / "source/format").read_text(encoding="utf-8").strip(), "3.0 (quilt)")
    self.assertEqual((pnpm_deb / "clean").read_text(encoding="utf-8").strip(), "target/debian/")
    self.assertEqual(
      (pnpm_deb / "pnpm.install").read_text(encoding="utf-8").strip(),
      "target/debian/${env:DEB_HOST_RUST_TYPE}/${env:PNPM_CARGO_PROFILE}/pnpm usr/bin",
    )
    docs_lines: List[str] = [
      line.strip()
      for line in (pnpm_deb / "pnpm.docs").read_text(encoding="utf-8").splitlines()
      if line.strip()
    ]
    self.assertEqual(docs_lines, ["README.md", "pnpm/npm/pnpm/THIRD-PARTY-NOTICES.md"])
    lintian_overrides: str = (pnpm_deb / "pnpm.lintian-overrides").read_text(encoding="utf-8")
    self.assertIn("pnpm: embedded-library libyaml*", lintian_overrides)

    control: str = (pnpm_deb / "control").read_text(encoding="utf-8")
    self.assertIn("Source: pnpm\n", control)
    self.assertIn("Package: pnpm\n", control)
    self.assertIn("Architecture: amd64 arm64\n", control)
    self.assertIn("debhelper-compat (= 13)", control)
    self.assertNotIn("rustc", control)
    self.assertNotIn("nodejs", control)

    rules_path: Path = pnpm_deb / "rules"
    self.assertTrue(bool(rules_path.stat().st_mode & stat.S_IXUSR), "pnpm/debian/rules must be executable")
    rules: str = rules_path.read_text(encoding="utf-8")
    self.assertIn("DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),x86-64-v3)", rules)
    self.assertIn("DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),armv8.2-a+crypto)", rules)
    self.assertIn("DEB_CFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)", rules)
    self.assertIn("DEB_CXXFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)", rules)
    self.assertIn("-C target-feature=+lse,+rdm,+dpb,+aes,+sha2", rules)
    self.assertIn("ifeq ($(DEBREPO_MARCH),baseline)", rules)
    self.assertIn("ifdef DEBREPO_RUSTFLAGS", rules)
    self.assertIn("PNPM_CARGO_PROFILE ?= release", rules)
    self.assertIn("export CARGO_NET_OFFLINE := true", rules)
    self.assertIn("dh_clean --exclude=.debian-cargo-home", rules)

    pkg_json: Dict[str, object] = json.loads((REPO_ROOT / "pnpm/pnpm/pnpm/npm/pnpm/package.json").read_text(encoding="utf-8"))
    upstream_version: str = str(pkg_json["version"])
    changelog: str = (pnpm_deb / "changelog").read_text(encoding="utf-8")
    self.assertTrue(changelog.startswith(f"pnpm ({upstream_version}-1) "))
    copyright_text: str = (pnpm_deb / "copyright").read_text(encoding="utf-8")
    self.assertIn("Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/", copyright_text)
    self.assertIn("PolyForm-Shield-1.0.0", copyright_text)

  def test_podlet_metadata_contract(self) -> None:
    podlet_deb: Path = REPO_ROOT / "podlet/debian"
    self.assertEqual((podlet_deb / "source/format").read_text(encoding="utf-8").strip(), "3.0 (quilt)")
    self.assertEqual((podlet_deb / "clean").read_text(encoding="utf-8").strip(), "target/debian/")
    self.assertEqual(
      (podlet_deb / "podlet.install").read_text(encoding="utf-8").strip(),
      "target/debian/${env:DEB_HOST_RUST_TYPE}/release/podlet usr/bin",
    )
    self.assertEqual((podlet_deb / "podlet.docs").read_text(encoding="utf-8").strip(), "README.md")

    control: str = (podlet_deb / "control").read_text(encoding="utf-8")
    self.assertIn("Source: podlet\n", control)
    self.assertIn("Package: podlet\n", control)
    self.assertIn("Architecture: amd64 arm64\n", control)
    self.assertIn("debhelper-compat (= 13)", control)
    self.assertNotIn("cargo", control)
    self.assertNotIn("rustc", control)
    self.assertIn("Recommends: podman\n", control)

    rules_path: Path = podlet_deb / "rules"
    self.assertTrue(bool(rules_path.stat().st_mode & stat.S_IXUSR), "podlet/debian/rules must be executable")
    rules: str = rules_path.read_text(encoding="utf-8")
    self.assertNotIn("include /usr/share/rustc/architecture.mk", rules)
    self.assertIn("DEB_HOST_RUST_TYPE := x86_64-unknown-linux-gnu", rules)
    self.assertIn("DEB_HOST_RUST_TYPE := aarch64-unknown-linux-gnu", rules)
    self.assertIn("DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),x86-64-v3)", rules)
    self.assertIn("DEBREPO_MARCH := $(or $(strip $(DEBREPO_MARCH)),armv8.2-a+crypto)", rules)
    self.assertIn("DEB_CFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)", rules)
    self.assertIn("DEB_CXXFLAGS_MAINT_APPEND := -march=$(DEBREPO_MARCH)", rules)
    self.assertIn("-C target-feature=+lse,+rdm,+dpb,+aes,+sha2", rules)
    self.assertIn("ifeq ($(DEBREPO_MARCH),baseline)", rules)
    self.assertIn("ifdef DEBREPO_RUSTFLAGS", rules)
    self.assertIn("export CARGO_NET_OFFLINE := true", rules)
    self.assertIn("dh_clean --exclude=.debian-cargo-home", rules)

    changelog: str = (podlet_deb / "changelog").read_text(encoding="utf-8")
    self.assertTrue(changelog.startswith("podlet (0.3.2-1) "))
    copyright_text: str = (podlet_deb / "copyright").read_text(encoding="utf-8")
    self.assertIn("License: MPL-2.0", copyright_text)


class TestPackageDebianWorkflow(unittest.TestCase):
  """Exercise unified scripts/package-debian.sh across pnpm, podlet, and non-Rust packages."""

  def setUp(self) -> None:
    self.temp_dir: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory(prefix="debrepo-workflow-test-")
    self.root: Path = Path(self.temp_dir.name).resolve()
    self.workspace: Path = self.root / "workspace"
    self.fake_bin: Path = self.root / "fake-bin"
    self.state_dir: Path = self.root / "fake-state"
    self.log_file: Path = self.state_dir / "invocations.log"
    self.os_release: Path = self.state_dir / "os-release"
    self.workspace.mkdir()
    self.fake_bin.mkdir()
    self.state_dir.mkdir()

    self.os_release.write_text('ID=debian\nVERSION_ID="13"\n', encoding="utf-8")

    # Install root scripts under isolated workspace with patched /etc/os-release path.
    (self.workspace / "scripts").mkdir()
    script_text: str = (REPO_ROOT / "scripts/package-debian.sh").read_text(encoding="utf-8")
    _write_executable(
      self.workspace / "scripts/package-debian.sh",
      script_text.replace("/etc/os-release", str(self.os_release)),
    )
    shutil.copy2(REPO_ROOT / "scripts/update-apt-repo.sh", self.workspace / "scripts/update-apt-repo.sh")
    (self.workspace / "scripts/update-apt-repo.sh").chmod(0o755)

    self._setup_pnpm_fixture()
    self._setup_podlet_fixture()
    self._setup_arch_all_script_fixture()
    self._install_fake_tools()

  def tearDown(self) -> None:
    self.temp_dir.cleanup()

  def _setup_pnpm_fixture(self) -> None:
    """Create managed pnpm/ packaging plus minimal upstream pnpm/pnpm/ fixture."""
    pkg_root: Path = self.workspace / "pnpm"
    upstream: Path = pkg_root / "pnpm"
    upstream.mkdir(parents=True)
    shutil.copytree(REPO_ROOT / "pnpm/debian", pkg_root / "debian")
    shutil.copy2(REPO_ROOT / "pnpm/package.sh", pkg_root / "package.sh")

    (upstream / "Cargo.toml").write_text('[workspace]\nmembers = ["pnpm/crates/cli"]\n', encoding="utf-8")
    (upstream / "Cargo.lock").write_text("# pnpm lock v1\n", encoding="utf-8")
    (upstream / "rust-toolchain.toml").write_text('[toolchain]\nchannel = "1.100.1"\n', encoding="utf-8")
    (upstream / "pnpm/npm/pnpm").mkdir(parents=True)
    (upstream / "pnpm/npm/pnpm/package.json").write_text(
      json.dumps({"name": "pnpm", "version": "12.30.1"}),
      encoding="utf-8",
    )
    (upstream / "pnpm/crates/config/src").mkdir(parents=True)
    (upstream / "pnpm/crates/config/src/defaults.rs").write_text(
      'pub const PNPM_VERSION: &str = "12.30.1";\n',
      encoding="utf-8",
    )
    # Include upstream debian/ and excluded directories to verify overlay and exclusion behavior.
    (upstream / "debian").mkdir()
    (upstream / "debian/upstream-stale.txt").write_text("must be replaced by managed debian/\n", encoding="utf-8")
    (upstream / "podlet").mkdir()
    (upstream / "podlet/sentinel.txt").write_text("must not copy\n", encoding="utf-8")
    (upstream / "node_modules/foo").mkdir(parents=True)
    (upstream / "node_modules/foo/index.js").write_text("module.exports = {};\n", encoding="utf-8")
    (upstream / ".git").mkdir()
    (upstream / ".git/HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

  def _setup_podlet_fixture(self) -> None:
    """Create managed podlet/ packaging plus minimal upstream podlet/podlet/ fixture."""
    pkg_root: Path = self.workspace / "podlet"
    upstream: Path = pkg_root / "podlet"
    upstream.mkdir(parents=True)
    shutil.copytree(REPO_ROOT / "podlet/debian", pkg_root / "debian")
    shutil.copy2(REPO_ROOT / "podlet/package.sh", pkg_root / "package.sh")

    (upstream / "Cargo.toml").write_text('[package]\nname = "podlet"\nversion = "0.3.2"\n', encoding="utf-8")
    (upstream / "Cargo.lock").write_text("# podlet lock v1\n", encoding="utf-8")
    (upstream / ".git").mkdir()
    (upstream / ".git/HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

  def _setup_arch_all_script_fixture(self) -> None:
    """Create a synthetic non-Rust Architecture: all package to prove build-system agnosticism."""
    pkg_root: Path = self.workspace / "hello-script"
    upstream: Path = pkg_root / "hello-script"
    deb_dir: Path = pkg_root / "debian"
    (deb_dir / "source").mkdir(parents=True)
    upstream.mkdir(parents=True)

    (upstream / "hello.sh").write_text("#!/usr/bin/env bash\necho 'hello 1.0.0'\n", encoding="utf-8")
    (deb_dir / "source/format").write_text("3.0 (quilt)\n", encoding="utf-8")
    (deb_dir / "control").write_text(
      "Source: hello-script\n"
      "Section: utils\n"
      "Priority: optional\n"
      "Maintainer: Test Maintainer <maint@example.com>\n"
      "Build-Depends: debhelper-compat (= 13)\n"
      "Standards-Version: 4.7.0\n\n"
      "Package: hello-script\n"
      "Architecture: all\n"
      "Depends: ${misc:Depends}\n"
      "Description: Sample architecture-independent script\n"
      " Sample package without Rust dependencies.\n",
      encoding="utf-8",
    )
    (deb_dir / "changelog").write_text(
      "hello-script (1.0.0-1) UNRELEASED; urgency=medium\n\n"
      "  * Initial release.\n\n"
      " -- Test Maintainer <maint@example.com>  Mon, 28 Dec 2026 12:00:00 +0800\n",
      encoding="utf-8",
    )
    _write_executable(deb_dir / "rules", "#!/usr/bin/make -f\n%:; dh $@ --buildsystem=none;\n")
    (pkg_root / "package.sh").write_text(
      "PKG_NAME='hello-script';\n"
      "PKG_SOURCE_DIR='hello-script';\n"
      "PKG_ARCHITECTURES=(all);\n"
      "PKG_REQUIRED_FILES=(hello.sh);\n"
      "PKG_BUILD_DEPS=();\n"
      "PKG_BUILD_TOOLS=();\n"
      "pkg_smoke_test() {\n"
      "  local out;\n"
      "  out=\"$(\"$extracted_dir/usr/bin/hello-script\" --version)\";\n"
      "  if [[ \"$out\" != 'hello-script 1.0.0' ]]; then exit 1; fi;\n"
      "}\n",
      encoding="utf-8",
    )

  def _install_fake_tools(self) -> None:
    """Install fake Debian/Cargo/GPG/reprepro shims to test workflow logic safely."""
    real_mv: str = shutil.which("mv") or "/bin/mv"
    py: str = shutil.which("python3") or "/usr/bin/python3"

    _write_executable(
      self.fake_bin / "realpath",
      f"""#!{py}
import os, sys
mode = None
args = []
i = 1
while i < len(sys.argv):
  a = sys.argv[i]
  if a == "--":
    args.extend(sys.argv[i + 1:])
    break
  elif a in ("-m", "-e"):
    mode = a
  else:
    args.append(a)
  i += 1
if len(args) != 1:
  sys.exit(1)
target = args[0]
if mode == "-e" and not os.path.exists(target):
  sys.stderr.write(f"realpath: {{target}}: No such file or directory\\n")
  sys.exit(1)
print(os.path.realpath(target))
""",
    )
    _write_executable(self.fake_bin / "nproc", "#!/usr/bin/env bash\nprintf '%s\\n' 4;\n")
    _write_executable(
      self.fake_bin / "mv",
      f"""#!{py}
import os, subprocess, sys
args = sys.argv[1:]
if "-T" in args and "--no-clobber" in args:
  filtered = [a for a in args if a not in ("-T", "--no-clobber", "--")]
  src, dst = filtered[0], filtered[1]
  if os.path.lexists(dst):
    sys.exit(0)
  os.rename(src, dst)
  sys.exit(0)
sys.exit(subprocess.call(["{real_mv}"] + args))
""",
    )
    _write_executable(
      self.fake_bin / "dpkg",
      f"""#!{py}
import os, re, sys
args = sys.argv[1:]
if args == ["--print-architecture"]:
  print(os.environ.get("FAKE_ARCH", "amd64"))
  sys.exit(0)
if len(args) == 2 and args[0] == "--validate-version":
  if not re.match(r"^([0-9]+:)?[0-9][A-Za-z0-9.+~:-]*$", args[1]):
    sys.stderr.write("invalid version\\n")
    sys.exit(1)
  sys.exit(0)
if len(args) == 4 and args[0] == "--compare-versions" and args[2] == "ge":
  def parse(v: str):
    return tuple(int(p) for p in v.split("-")[0].split("."))
  sys.exit(0 if parse(args[1]) >= parse(args[3]) else 1)
sys.exit(1)
""",
    )
    _write_executable(
      self.fake_bin / "dpkg-deb",
      f"""#!{py}
import json, os, pathlib, sys
args = sys.argv[1:]
if len(args) == 3 and args[0] == "-f":
  data = json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))
  print(data.get(args[2], ""))
  sys.exit(0)
if len(args) == 2 and args[0] in ("--info", "--contents"):
  data = json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))
  print(json.dumps(data))
  sys.exit(0)
if len(args) == 3 and args[0] == "--extract":
  pkg, dest = pathlib.Path(args[1]), pathlib.Path(args[2])
  meta = json.loads(pkg.read_text(encoding="utf-8"))
  name = meta["Package"]
  bin_path = dest / "usr/bin" / name
  bin_path.parent.mkdir(parents=True, exist_ok=True)
  if name == "pnpm":
    ver = os.environ.get("FAKE_EXTRACTED_VERSION", "12.30.1")
    fail_init = os.environ.get("FAKE_FAIL_SMOKE_INIT", "0") == "1"
    bin_path.write_text(
      "#!/usr/bin/env bash\\n"
      f"printf 'smoke-cwd=%s manage=%s args=%s\\\\n' \\"$PWD\\" \\"${{{{PNPM_CONFIG_MANAGE_PACKAGE_MANAGER_VERSIONS:-}}}}\\" \\"$*\\" >> {str(self.log_file)!r};\\n"
      "if [[ \\"$1\\" == --version ]]; then\\n"
      f"  printf '%s\\\\n' {{ver!r}};\\n"
      "elif [[ \\"$1\\" == --help ]]; then\\n"
      "  printf 'Usage: pnpm [OPTIONS] <COMMAND>\\\\n';\\n"
      "elif [[ \\"$1\\" == init ]]; then\\n"
      f"  if [[ {{int(fail_init)}} == 1 ]]; then exit 0; fi;\\n"
      "  printf '{{\\\"name\\\": \\\"smoke\\\"}}\\\\n' > package.json;\\n"
      "fi;\\n",
      encoding="utf-8",
    )
  elif name == "podlet":
    ver = os.environ.get("FAKE_EXTRACTED_VERSION", "0.3.2")
    bad_quadlet = os.environ.get("FAKE_FAIL_QUADLET", "0") == "1"
    bin_path.write_text(
      "#!/usr/bin/env bash\\n"
      "if [[ \\"$1\\" == --version ]]; then\\n"
      f"  printf 'podlet %s\\\\n' {{ver!r}};\\n"
      "else\\n"
      f"  if [[ {{int(bad_quadlet)}} == 1 ]]; then printf 'broken\\\\n'; exit 0; fi;\\n"
      "  printf '[Container]\\nImage=quay.io/podman/hello\\n';\\n"
      "fi;\\n",
      encoding="utf-8",
    )
  else:
    bin_path.write_text(
      "#!/usr/bin/env bash\\n"
      f"printf '%s 1.0.0\\\\n' {{name!r}};\\n",
      encoding="utf-8",
    )
  bin_path.chmod(0o755)
  sys.exit(0)
sys.exit(1)
""",
    )
    _write_executable(
      self.fake_bin / "rustc",
      f"""#!/usr/bin/env bash
printf 'rustc cwd=%s args=%s\\n' "$PWD" "$*" >> "{self.log_file}";
if [[ "$1" == --version ]]; then
  printf 'rustc %s (fake)\\n' "${{FAKE_RUSTC_VERSION:-1.100.1}}";
elif [[ "$1" == -vV ]]; then
  arch="${{FAKE_ARCH:-amd64}}";
  if [[ "$arch" == arm64 ]]; then default_host=aarch64-unknown-linux-gnu; else default_host=x86_64-unknown-linux-gnu; fi;
  printf 'host: %s\\n' "${{FAKE_RUST_HOST:-$default_host}}";
fi;
""",
    )
    _write_executable(
      self.fake_bin / "cargo",
      f"""#!/usr/bin/env bash
printf 'cargo offline=%s home=%s args=%s\\n' "${{CARGO_NET_OFFLINE:-}}" "${{CARGO_HOME:-}}" "$*" >> "{self.log_file}";
if [[ "$1" == metadata ]]; then
  printf '{{"packages":[{{"name":"podlet","version":"0.3.2"}}]}}\\n';
fi;
exit 0;
""",
    )
    _write_executable(
      self.fake_bin / "dpkg-parsechangelog",
      f"""#!{py}
import pathlib, re, sys
args = sys.argv[1:]
changelog = pathlib.Path("debian/changelog")
i = 0
while i < len(args):
  if args[i] == "--file":
    changelog = pathlib.Path(args[i + 1])
    i += 2
  elif args[i] == "--show-field":
    i += 2
  else:
    i += 1
first = changelog.read_text(encoding="utf-8").splitlines()[0]
m = re.match(r"^[^ ]+ \\(([^)]+)\\)", first)
if not m:
  sys.exit(1)
print(m.group(1))
""",
    )
    _write_executable(
      self.fake_bin / "dch",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
changelog = pathlib.Path("debian/changelog")
pkg = "unknown"
ver = ""
dist = "trixie"
msg = args[-1]
for idx, a in enumerate(args):
  if a == "--changelog":
    changelog = pathlib.Path(args[idx + 1])
  elif a == "--package":
    pkg = args[idx + 1]
  elif a == "--newversion":
    ver = args[idx + 1]
  elif a == "--distribution":
    dist = args[idx + 1]
name = os.environ.get("DEBFULLNAME", "Unknown")
email = os.environ.get("DEBEMAIL", "unknown@example.com")
changelog.write_text(
  f"{{pkg}} ({{ver}}) {{dist}}; urgency=medium\\n\\n  * {{msg}}\\n\\n -- {{name}} <{{email}}>  Fri, 18 Dec 2026 12:00:00 +0800\\n",
  encoding="utf-8",
)
""",
    )
    _write_executable(
      self.fake_bin / "dpkg-buildpackage",
      f"""#!{py}
import json, os, pathlib, re, sys
log = pathlib.Path({str(self.log_file)!r})
control_text = pathlib.Path("debian/control").read_text(encoding="utf-8")
pkg_match = re.search(r"^Package: (.+)$", control_text, re.M)
arch_match = re.search(r"^Architecture: (.+)$", control_text, re.M)
maint_match = re.search(r"^Maintainer: (.+)$", control_text, re.M)
control_pkg = pkg_match.group(1).strip() if pkg_match else "unknown"
control_arch = arch_match.group(1).strip() if arch_match else "amd64 arm64"
maintainer = maint_match.group(1).strip() if maint_match else ""
with log.open("a", encoding="utf-8") as fh:
  fh.write(
    f"dpkg-buildpackage pkg={{control_pkg}} args={{' '.join(sys.argv[1:])}} "
    f"deb_opts={{os.environ.get('DEB_BUILD_OPTIONS', '')}} "
    f"deb_profiles={{os.environ.get('DEB_BUILD_PROFILES', '')}} "
    f"march={{os.environ.get('DEBREPO_MARCH', '')}} "
    f"cargo_profile={{os.environ.get('PNPM_CARGO_PROFILE', '')}} "
    f"offline={{os.environ.get('CARGO_NET_OFFLINE', '')}} "
    f"has_upstream_stale_debian={{int(pathlib.Path('debian/upstream-stale.txt').exists())}} "
    f"has_podlet={{int(pathlib.Path('podlet').exists())}} "
    f"has_node_modules={{int(pathlib.Path('node_modules').exists())}} "
    f"has_git={{int(pathlib.Path('.git').exists())}}\\n"
  )
if os.environ.get("FAKE_MUTATE_LOCKFILE") == "1" and pathlib.Path("Cargo.lock").exists():
  pathlib.Path("Cargo.lock").write_text("# mutated\\n", encoding="utf-8")
if os.environ.get("FAKE_FAIL_BUILD") == "1":
  sys.exit(1)
changelog_text = pathlib.Path("debian/changelog").read_text(encoding="utf-8")
ver = re.match(r"^[^ ]+ \\(([^)]+)\\)", changelog_text.splitlines()[0]).group(1)
with log.open("a", encoding="utf-8") as fh:
  fh.write(f"built-changelog-lines={{len(changelog_text.splitlines())}} maint={{maintainer}}\\n")
host_arch = os.environ.get("FAKE_ARCH", "amd64")
deb_arch = "all" if control_arch == "all" else host_arch
archive_ver = ver.split(":", 1)[-1]
parent = pathlib.Path("..").resolve()
pkg_name = os.environ.get("FAKE_BUILT_PKG_NAME", control_pkg)
deb_path = parent / f"{{control_pkg}}_{{archive_ver}}_{{deb_arch}}.deb"
dbgsym_path = parent / f"{{control_pkg}}-dbgsym_{{archive_ver}}_{{deb_arch}}.deb"
changes_path = parent / f"{{control_pkg}}_{{archive_ver}}_{{host_arch}}.changes"
buildinfo_path = parent / f"{{control_pkg}}_{{archive_ver}}_{{host_arch}}.buildinfo"
deb_path.write_text(json.dumps({{
  "Package": pkg_name,
  "Version": ver,
  "Architecture": deb_arch,
  "Maintainer": maintainer,
  "Payload": f"built-{{control_pkg}}-{{ver}}-{{deb_arch}}",
}}, sort_keys=True), encoding="utf-8")
if control_pkg == "pnpm" and os.environ.get("PNPM_CARGO_PROFILE") == "release-debug":
  dbgsym_path.write_text("dbgsym-data\\n", encoding="utf-8")
signed_marker = "SIGNED" if "--no-sign" not in sys.argv[1:] else "UNSIGNED"
changes_path.write_text(f"Changes: {{ver}} {{signed_marker}}\\n", encoding="utf-8")
buildinfo_path.write_text(f"Buildinfo: {{ver}} {{signed_marker}}\\n", encoding="utf-8")
""",
    )
    _write_executable(
      self.fake_bin / "lintian",
      f"""#!/usr/bin/env bash
printf 'lintian %s\\n' "$*" >> "{self.log_file}";
if [[ "${{FAKE_FAIL_LINTIAN:-0}}" == 1 ]]; then exit 1; fi;
""",
    )
    _write_executable(
      self.fake_bin / "dscverify",
      f"""#!/usr/bin/env bash
printf 'dscverify %s\\n' "$*" >> "{self.log_file}";
if [[ "${{FAKE_FAIL_DSCVERIFY:-0}}" == 1 ]]; then exit 1; fi;
""",
    )
    _write_executable(
      self.fake_bin / "gpg",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"gpg {{' '.join(args)}}\\n")
avail = os.environ.get("FAKE_GPG_KEY", {FINGERPRINT_A!r}).upper()
if "--list-secret-keys" in args:
  req = args[-1].upper()
  if req == avail:
    print(f"fpr:::::::::{{avail}}:")
  sys.exit(0)
if "--detach-sign" in args:
  out_idx = args.index("--output") + 1
  pathlib.Path(args[out_idx]).write_text("sig\\n", encoding="utf-8")
  sys.exit(0)
if "--export" in args:
  sys.stdout.write(f"PUBKEY:{{avail}}\\n")
  sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
      self.fake_bin / "gpgv",
      f"""#!/usr/bin/env bash
printf 'gpgv %s\\n' "$*" >> "{self.log_file}";
if [[ "${{FAKE_FAIL_GPGV:-0}}" == 1 ]]; then exit 1; fi;
""",
    )
    _write_executable(
      self.fake_bin / "reprepro",
      f"""#!{py}
import json, os, pathlib, shutil, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"reprepro {{' '.join(args)}}\\n")
basedir = pathlib.Path(args[args.index("--basedir") + 1])
outdir = pathlib.Path(args[args.index("--outdir") + 1])
db_file = basedir / "db/packages.json"
db_file.parent.mkdir(parents=True, exist_ok=True)
records = json.loads(db_file.read_text(encoding="utf-8")) if db_file.exists() else {{}}
if "includedeb" in args:
  idx = args.index("includedeb")
  deb = pathlib.Path(args[idx + 2])
  meta = json.loads(deb.read_text(encoding="utf-8"))
  pkg = meta["Package"]
  pool_dir = outdir / f"pool/main/{{pkg[0]}}/{{pkg}}"
  pool_dir.mkdir(parents=True, exist_ok=True)
  dest = pool_dir / deb.name
  if os.environ.get("FAKE_SKIP_REPREPRO_IMPORT") != "1":
    shutil.copy2(deb, dest)
    arches = ["amd64", "arm64"] if meta["Architecture"] == "all" else [meta["Architecture"]]
    for a in arches:
      records[f"{{pkg}}:{{a}}"] = {{"version": meta["Version"], "file": str(dest)}}
    db_file.write_text(json.dumps(records, sort_keys=True), encoding="utf-8")
  sys.exit(0)
if "export" in args:
  dist = outdir / "dists/trixie"
  dist.mkdir(parents=True, exist_ok=True)
  (dist / "Release").write_text("Suite: trixie\\n", encoding="utf-8")
  (dist / "Release.gpg").write_text("sig\\n", encoding="utf-8")
  (dist / "InRelease").write_text("Suite: trixie\\n", encoding="utf-8")
  sys.exit(0)
if "check" in args or "checkpool" in args:
  sys.exit(0)
if "list" in args:
  arch = args[args.index("--architecture") + 1]
  fmt = args[args.index("--list-format") + 1]
  pkg = args[-1]
  rec = records.get(f"{{pkg}}:{{arch}}")
  if rec:
    if "${{version}}" in fmt:
      print(rec["version"])
    elif "${{$fullfilename}}" in fmt:
      print(rec["file"])
  sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
      self.fake_bin / "apt-get",
      f"""#!/usr/bin/env bash
printf 'apt-get %s\\n' "$*" >> "{self.log_file}";
""",
    )
    _write_executable(
      self.fake_bin / "sudo",
      f"""#!/usr/bin/env bash
printf 'sudo %s\\n' "$*" >> "{self.log_file}";
if [[ "$1" == -n ]]; then shift; fi;
exec "$@";
""",
    )
    _write_executable(
      self.fake_bin / "jq",
      f"""#!{py}
import json, pathlib, sys
args = sys.argv[1:]
expr = [a for a in args if not a.startswith("-")][0]
if len(args) >= 2 and pathlib.Path(args[-1]).is_file():
  data = json.loads(pathlib.Path(args[-1]).read_text(encoding="utf-8"))
else:
  data = json.loads(sys.stdin.read())
if "packages[]" in expr:
  val = data["packages"][0]["version"]
else:
  val = data.get("version")
if not val:
  sys.exit(1)
print(val)
""",
    )
    for simple in ("dh", "cmake", "pkg-config", "git"):
      _write_executable(self.fake_bin / simple, "#!/usr/bin/env bash\nexit 0;\n")

  def _run_workflow(
    self,
    args: List[str],
    extra_env: Optional[Dict[str, str]] = None,
    cwd: Optional[Path] = None,
    script: Optional[Path] = None,
  ) -> subprocess.CompletedProcess[str]:
    env: Dict[str, str] = {
      "PATH": f"{self.fake_bin}:/usr/bin:/bin",
      "HOME": str(self.root / "home"),
      "TMPDIR": str(self.root / "tmp"),
    }
    Path(env["HOME"]).mkdir(exist_ok=True)
    Path(env["TMPDIR"]).mkdir(exist_ok=True)
    if extra_env:
      env.update(extra_env)
    target_script: Path = script or (self.workspace / "scripts/package-debian.sh")
    return subprocess.run(
      ["bash", str(target_script), *args],
      cwd=str(cwd or self.workspace),
      env=env,
      capture_output=True,
      text=True,
      check=False,
    )

  def test_real_script_help_has_no_side_effects(self) -> None:
    res: subprocess.CompletedProcess[str] = self._run_workflow(
      ["--help"],
      script=REPO_ROOT / "scripts/package-debian.sh",
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertIn("DEBREPO_PACKAGE", res.stdout)
    self.assertIn("--package NAME", res.stdout)
    self.assertFalse(self.log_file.exists())

  def test_validation_rejects_bad_inputs(self) -> None:
    cases: List[Tuple[List[str], Dict[str, str], str]] = [
      (["--action", "build"], {}, "--package"),
      (["--package", "Bad_Name", "--action", "build"], {}, "--package"),
      (["--package", "missingpkg", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--no-sign-build"], {}, "Missing package manifest"),
      (["--package", "pnpm", "--action", "invalid"], {}, "Invalid action"),
      (["--package", "pnpm", "--action", "build", "--username", "Bad<Name>", "--email", "a@example.com", "--no-sign-build"], {}, "--username"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "not-an-email", "--no-sign-build"], {}, "--email"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--version", "-1", "--no-sign-build"], {}, "Invalid Debian version"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--jobs", "0", "--no-sign-build"], {}, "--jobs"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--march", "bad space", "--no-sign-build"], {}, "Invalid --march"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--march", "bad;cmd", "--no-sign-build"], {}, "Invalid --march"),
      (["--package", "hello-script", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--march", "x86-64-v3", "--no-sign-build"], {}, "does not accept --march"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--profile", "dev", "--no-sign-build"], {}, "Invalid build profile"),
      (["--package", "podlet", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--profile", "release", "--no-sign-build"], {}, "does not define custom --profile"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--gpg-sign-key", "SHORT"], {}, "full primary-key fingerprint"),
      (["--package", "pnpm", "--action", "repo", "--gpg-sign-key", FINGERPRINT_A], {}, "--amd64-package"),
      (["--package", "pnpm", "--action", "repo", "--gpg-sign-key", FINGERPRINT_A, "--all-package", "/tmp/x.deb"], {}, "architecture-specific"),
      (["--package", "hello-script", "--action", "repo", "--gpg-sign-key", FINGERPRINT_A, "--amd64-package", "/tmp/x.deb"], {}, "use --all-package"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--no-sign-build", "--amd64-package", "/tmp/x.deb"], {}, "only to repo/all"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--no-sign-build"], {"DEBREPO_CI": "maybe"}, "Invalid boolean"),
      (["--package", "pnpm", "--action", "build", "--username", "Good Name", "--email", "a@example.com", "--no-sign-build", "--output-dir", str(self.workspace)], {}, "dedicated subdirectories"),
    ]
    for args, extra_env, expected in cases:
      with self.subTest(args=args, extra_env=extra_env):
        res: subprocess.CompletedProcess[str] = self._run_workflow(args, extra_env=extra_env)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(expected, res.stderr)

  def test_rejects_non_debian_13_host(self) -> None:
    self.os_release.write_text('ID=debian\nVERSION_ID="12"\n', encoding="utf-8")
    res: subprocess.CompletedProcess[str] = self._run_workflow(
      ["--package", "podlet", "--action", "build", "--username", "Dev Name", "--email", "dev@example.com", "--no-sign-build"],
    )
    self.assertNotEqual(res.returncode, 0)
    self.assertIn("native Debian 13", res.stderr)

  def test_pnpm_signed_all_overlays_debian_and_preserves_files(self) -> None:
    orig_control: str = (self.workspace / "pnpm/debian/control").read_text(encoding="utf-8")
    orig_changelog: str = (self.workspace / "pnpm/debian/changelog").read_text(encoding="utf-8")
    orig_lock: str = (self.workspace / "pnpm/pnpm/Cargo.lock").read_text(encoding="utf-8")

    out_dir: Path = self.root / "out-pnpm"
    repo_dir: Path = self.root / "repo"
    cache_dir: Path = self.root / "cache-pnpm"
    caller_dir: Path = self.root / "caller"
    caller_dir.mkdir()

    res: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "pnpm",
        "--username",
        "CLI Maintainer",
        "--email",
        "cli@example.com",
        "--gpg-sign-key",
        FINGERPRINT_A.lower(),
        "--output-dir",
        str(out_dir),
        "--repo-dir",
        str(repo_dir),
        "--cache-dir",
        str(cache_dir),
        "--jobs",
        "2",
      ],
      extra_env={
        "DEBREPO_USERNAME": "Env Maintainer",
        "DEBFULLNAME": "Debian Fallback",
        "DEB_BUILD_OPTIONS": "nocheck",
        "DEB_BUILD_PROFILES": "nocheck",
      },
      cwd=caller_dir,
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertIn("Verified build artifacts:", res.stdout)
    self.assertIn("Verified local APT repository:", res.stdout)

    # Managed debian/ and upstream lockfile must remain untouched.
    self.assertEqual((self.workspace / "pnpm/debian/control").read_text(encoding="utf-8"), orig_control)
    self.assertEqual((self.workspace / "pnpm/debian/changelog").read_text(encoding="utf-8"), orig_changelog)
    self.assertEqual((self.workspace / "pnpm/pnpm/Cargo.lock").read_text(encoding="utf-8"), orig_lock)

    artifact_dir: Path = out_dir / "12.30.1-1/amd64"
    self.assertTrue((artifact_dir / "pnpm_12.30.1-1_amd64.deb").is_file())
    self.assertFalse((artifact_dir / "pnpm-dbgsym_12.30.1-1_amd64.deb").exists())
    self.assertFalse((out_dir / "12.30.1-1/.amd64.lock").exists())

    log_text: str = self.log_file.read_text(encoding="utf-8")
    self.assertIn(f"rustc cwd={self.workspace / 'pnpm/pnpm'}", log_text)
    self.assertIn("has_upstream_stale_debian=0", log_text)
    self.assertIn("has_podlet=0 has_node_modules=0 has_git=0", log_text)
    self.assertIn("deb_opts=parallel=2 deb_profiles= march=x86-64-v3 cargo_profile=release offline=true", log_text)
    self.assertIn(f"--sign-key={FINGERPRINT_A} --force-sign", log_text)
    self.assertIn("manage=false args=--version", log_text)
    self.assertIn("manage=false args=init --bare --no-init-package-manager", log_text)

  def test_pnpm_rust_toolchain_and_install_deps_and_profile_debug(self) -> None:
    # Older rustc is rejected with rustup instructions.
    res_old: subprocess.CompletedProcess[str] = self._run_workflow(
      ["--package", "pnpm", "--action", "build", "--username", "Dev", "--email", "dev@example.com", "--no-sign-build"],
      extra_env={"FAKE_RUSTC_VERSION": "1.85.1"},
    )
    self.assertNotEqual(res_old.returncode, 0)
    self.assertIn("rustc >= 1.100.1", res_old.stderr)
    self.assertIn("rustup toolchain install 1.100.1", res_old.stderr)

    # --install-deps on pnpm excludes Debian's older rustc/cargo and emits -dbgsym on release-debug.
    out_dbg: Path = self.root / "out-pnpm-dbg"
    res_dbg: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "pnpm",
        "--action",
        "build",
        "--username",
        "CI User",
        "--email",
        "ci@example.com",
        "--gpg-sign-key",
        FINGERPRINT_A,
        "--output-dir",
        str(out_dbg),
        "--profile",
        "release-debug",
        "--install-deps",
        "--ci",
      ],
      extra_env={"DEBREPO_PROFILE": "release"},
    )
    self.assertEqual(res_dbg.returncode, 0, res_dbg.stderr)
    self.assertTrue((out_dbg / "12.30.1-1/amd64/pnpm-dbgsym_12.30.1-1_amd64.deb").is_file())
    log_text: str = self.log_file.read_text(encoding="utf-8")
    apt_installs: List[str] = [line for line in log_text.splitlines() if line.startswith("apt-get install ")]
    self.assertEqual(len(apt_installs), 1)
    self.assertIn("cmake", apt_installs[0])
    self.assertNotIn(" rustc", apt_installs[0])
    self.assertNotIn(" cargo", apt_installs[0])
    self.assertIn("--pinentry-mode error", log_text)

  def test_podlet_build_install_deps_and_quadlet_smoke_check(self) -> None:
    out_dir: Path = self.root / "out-podlet"
    repo_dir: Path = self.root / "shared-repo"
    res: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--username",
        "Podlet Maint",
        "--email",
        "maint@example.com",
        "--gpg-sign-key",
        FINGERPRINT_A,
        "--output-dir",
        str(out_dir),
        "--repo-dir",
        str(repo_dir),
        "--install-deps",
      ],
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertTrue((out_dir / "0.3.2-1/amd64/podlet_0.3.2-1_amd64.deb").is_file())
    log_text: str = self.log_file.read_text(encoding="utf-8")
    apt_installs: List[str] = [line for line in log_text.splitlines() if line.startswith("apt-get install ")]
    # When cargo/rustc are already on PATH (e.g., rustup), --install-deps must not install conflicting APT cargo/rustc.
    self.assertIn(" jq", apt_installs[0])
    self.assertNotIn(" cargo", apt_installs[0])
    self.assertNotIn(" rustc", apt_installs[0])

    # Older rustc (< 1.85) must be rejected cleanly with guidance for both Debian and rustup.
    res_old: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Podlet Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
      ],
      extra_env={"FAKE_RUSTC_VERSION": "1.84.0"},
    )
    self.assertNotEqual(res_old.returncode, 0)
    self.assertIn("podlet requires rustc >= 1.85", res_old.stderr)
    self.assertIn("rustup", res_old.stderr)

    # Broken Quadlet output must fail smoke check and publish nothing.
    out_fail: Path = self.root / "out-podlet-fail"
    res_fail: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Podlet Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--output-dir",
        str(out_fail),
      ],
      extra_env={"FAKE_FAIL_QUADLET": "1"},
    )
    self.assertNotEqual(res_fail.returncode, 0)
    self.assertIn("expected Quadlet", res_fail.stderr)
    self.assertFalse((out_fail / "0.3.2-1/amd64").exists())

    # When rustc is absent from PATH, missing-tool guidance and --install-deps both include cargo/rustc.
    (self.fake_bin / "rustc").unlink()
    self.log_file.unlink()
    res_missing: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Podlet Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--install-deps",
      ],
    )
    self.assertNotEqual(res_missing.returncode, 0)
    self.assertIn("Missing required tools: rustc", res_missing.stderr)
    self.assertIn("rustup", res_missing.stderr)
    missing_apt_installs: List[str] = [
      line for line in self.log_file.read_text(encoding="utf-8").splitlines() if line.startswith("apt-get install ")
    ]
    self.assertIn(" cargo", missing_apt_installs[0])
    self.assertIn(" rustc", missing_apt_installs[0])

  def test_non_rust_arch_all_package_works_without_cargo_or_rustc(self) -> None:
    # Remove rustc/cargo from fake_bin to prove package-debian.sh has zero hardcoded Rust requirements.
    (self.fake_bin / "rustc").unlink()
    (self.fake_bin / "cargo").unlink()
    out_dir: Path = self.root / "out-all"
    repo_dir: Path = self.root / "repo-all"
    res: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "hello-script",
        "--username",
        "Script Maint",
        "--email",
        "maint@example.com",
        "--gpg-sign-key",
        FINGERPRINT_A,
        "--output-dir",
        str(out_dir),
        "--repo-dir",
        str(repo_dir),
      ],
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertTrue((out_dir / "1.0.0-1/all/hello-script_1.0.0-1_all.deb").is_file())
    self.assertIn("Verified local APT repository:", res.stdout)

  def test_repo_only_does_not_require_upstream_submodule_and_checks_contents(self) -> None:
    # Remove upstream submodule directory to simulate a lightweight CI repo-publisher job.
    shutil.rmtree(self.workspace / "podlet/podlet")
    incoming: Path = self.root / "incoming"
    incoming.mkdir()
    amd64_deb: Path = incoming / "podlet_0.3.2-1_amd64.deb"
    arm64_deb: Path = incoming / "podlet_0.3.2-1_arm64.deb"
    _make_fake_deb(amd64_deb, "podlet", "0.3.2-1", "amd64", "Maint <m@example.com>", payload="amd64-bytes")
    _make_fake_deb(arm64_deb, "podlet", "0.3.2-1", "arm64", "Maint <m@example.com>", payload="arm64-bytes")
    repo_dir: Path = self.root / "repo-only"

    res: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "repo",
        "--gpg-sign-key",
        FINGERPRINT_A,
        "--amd64-package",
        str(amd64_deb),
        "--arm64-package",
        str(arm64_deb),
        "--repo-dir",
        str(repo_dir),
      ],
    )
    self.assertEqual(res.returncode, 0, res.stderr)

    # Skipped reprepro import with changed bytes must fail verification.
    _make_fake_deb(amd64_deb, "podlet", "0.3.2-1", "amd64", "Maint <m@example.com>", payload="changed-bytes")
    res_skip: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "repo",
        "--gpg-sign-key",
        FINGERPRINT_A,
        "--amd64-package",
        str(amd64_deb),
        "--repo-dir",
        str(repo_dir),
      ],
      extra_env={"FAKE_SKIP_REPREPRO_IMPORT": "1"},
    )
    self.assertNotEqual(res_skip.returncode, 0)
    self.assertIn("identical contents", res_skip.stderr)

  def test_verification_failures_cleanup_and_publish_nothing(self) -> None:
    cases: List[Tuple[str, Dict[str, str], str]] = [
      ("lockfile-drift", {"FAKE_MUTATE_LOCKFILE": "1"}, ""),
      ("wrong-package-name", {"FAKE_BUILT_PKG_NAME": "other"}, "Unexpected Package"),
      ("lintian-fail", {"FAKE_FAIL_LINTIAN": "1"}, ""),
      ("dscverify-fail", {"FAKE_FAIL_DSCVERIFY": "1"}, ""),
      ("bad-extracted-version", {"FAKE_EXTRACTED_VERSION": "0.0.1"}, "Unexpected extracted executable version"),
      ("failed-smoke-init", {"FAKE_FAIL_SMOKE_INIT": "1"}, "did not pass offline CLI smoke checks"),
    ]
    for label, extra_env, expected_stderr in cases:
      with self.subTest(case=label):
        out_dir: Path = self.root / f"out-{label}"
        res: subprocess.CompletedProcess[str] = self._run_workflow(
          [
            "--package",
            "pnpm",
            "--action",
            "build",
            "--username",
            "Tester",
            "--email",
            "tester@example.com",
            "--no-sign-build",
            "--output-dir",
            str(out_dir),
          ],
          extra_env=extra_env,
        )
        self.assertNotEqual(res.returncode, 0)
        if expected_stderr:
          self.assertIn(expected_stderr, res.stderr)
        self.assertFalse((out_dir / "12.30.1-1/amd64").exists())
        self.assertFalse((out_dir / "12.30.1-1/.amd64.lock").exists())

  def test_march_defaults_and_override_precedence(self) -> None:
    # 1. arm64 defaults to armv8.2-a+crypto.
    out_arm64: Path = self.root / "out-march-arm64"
    res_arm64: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Arm Maint",
        "--email",
        "arm@example.com",
        "--no-sign-build",
        "--output-dir",
        str(out_arm64),
      ],
      extra_env={"FAKE_ARCH": "arm64"},
    )
    self.assertEqual(res_arm64.returncode, 0, res_arm64.stderr)
    self.assertIn("march=armv8.2-a+crypto", self.log_file.read_text(encoding="utf-8"))

    # 2. Per-package manifest override (PKG_AMD64_MARCH) applies when CLI and env are unset.
    pkg_manifest: Path = self.workspace / "podlet/package.sh"
    orig_manifest: str = pkg_manifest.read_text(encoding="utf-8")
    pkg_manifest.write_text(f"{orig_manifest}\nPKG_AMD64_MARCH='x86-64-v2';\n", encoding="utf-8")

    self.log_file.unlink()
    out_pkg: Path = self.root / "out-march-pkg"
    res_pkg: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--output-dir",
        str(out_pkg),
      ],
    )
    self.assertEqual(res_pkg.returncode, 0, res_pkg.stderr)
    self.assertIn("march=x86-64-v2", self.log_file.read_text(encoding="utf-8"))

    # 3. Environment DEBREPO_MARCH overrides PKG_AMD64_MARCH.
    self.log_file.unlink()
    out_env: Path = self.root / "out-march-env"
    res_env: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--output-dir",
        str(out_env),
      ],
      extra_env={"DEBREPO_MARCH": "baseline"},
    )
    self.assertEqual(res_env.returncode, 0, res_env.stderr)
    self.assertIn("march=baseline", self.log_file.read_text(encoding="utf-8"))

    # 4. CLI --march overrides DEBREPO_MARCH and PKG_AMD64_MARCH.
    self.log_file.unlink()
    out_cli: Path = self.root / "out-march-cli"
    res_cli: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "podlet",
        "--action",
        "build",
        "--username",
        "Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--march",
        "x86-64-v4",
        "--output-dir",
        str(out_cli),
      ],
      extra_env={"DEBREPO_MARCH": "baseline"},
    )
    self.assertEqual(res_cli.returncode, 0, res_cli.stderr)
    self.assertIn("march=x86-64-v4", self.log_file.read_text(encoding="utf-8"))

    # 5. Architecture: all package leaves DEBREPO_MARCH unset.
    self.log_file.unlink()
    out_all: Path = self.root / "out-march-all"
    res_all: subprocess.CompletedProcess[str] = self._run_workflow(
      [
        "--package",
        "hello-script",
        "--action",
        "build",
        "--username",
        "Maint",
        "--email",
        "maint@example.com",
        "--no-sign-build",
        "--output-dir",
        str(out_all),
      ],
    )
    self.assertEqual(res_all.returncode, 0, res_all.stderr)
    self.assertIn("march= cargo_profile=", self.log_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
  unittest.main()
