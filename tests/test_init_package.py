from __future__ import annotations

import json
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple


REPO_ROOT: Path = Path(__file__).resolve().parent.parent
INIT_SCRIPT: Path = REPO_ROOT / "scripts/init-package.sh"


def _write_executable(path: Path, content: str) -> None:
  """Write a script file and mark it executable for isolated fake-tool shims."""
  path.write_text(content, encoding="utf-8")
  path.chmod(0o755)


class TestInitPackageScript(unittest.TestCase):
  """Exercise scripts/init-package.sh with fake dh_make, dch, licensecheck, and git."""

  def setUp(self) -> None:
    self.temp_dir: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory(prefix="debrepo-init-test-")
    self.root: Path = Path(self.temp_dir.name).resolve()
    self.workspace: Path = self.root / "workspace"
    self.fake_bin: Path = self.root / "fake-bin"
    self.log_file: Path = self.root / "init.log"
    self.workspace.mkdir()
    self.fake_bin.mkdir()

    (self.workspace / "scripts").mkdir()
    shutil.copy2(INIT_SCRIPT, self.workspace / "scripts/init-package.sh")
    (self.workspace / "scripts/init-package.sh").chmod(0o755)
    self._install_fake_tools()

  def tearDown(self) -> None:
    self.temp_dir.cleanup()

  def _install_fake_tools(self) -> None:
    """Provide isolated fake dh_make, dch, dpkg, licensecheck, git, apt-get, and sudo shims."""
    py: str = shutil.which("python3") or "/usr/bin/python3"

    _write_executable(
      self.fake_bin / "dh_make",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"dh_make cwd={{os.getcwd()}} name={{os.environ.get('DEBFULLNAME', '')}} args={{' '.join(args)}}\\n")
pkg_ver = args[args.index("--packagename") + 1]
pkg, ver = pkg_ver.split("_", 1)
deb = pathlib.Path("debian")
(deb / "source").mkdir(parents=True, exist_ok=True)
(deb / "source/format").write_text("3.0 (quilt)\\n", encoding="utf-8")
(deb / "control").write_text(
  f"Source: {{pkg}}\\nSection: unknown\\nPriority: optional\\n"
  f"Maintainer: Placeholder <placeholder@example.com>\\n"
  f"Build-Depends: debhelper-compat (= 13)\\n"
  f"Standards-Version: 4.7.0\\n\\n"
  f"Package: {{pkg}}\\nArchitecture: any\\nDepends: ${{{{shlibs:Depends}}}}, ${{{{misc:Depends}}}}\\n"
  f"Description: <insert up to 60 chars description>\\n <insert long description>\\n",
  encoding="utf-8",
)
rules = deb / "rules"
rules.write_text("#!/usr/bin/make -f\\n%:\\n\\tdh $@\\n", encoding="utf-8")
rules.chmod(0o644)
(deb / "changelog").write_text(
  f"{{pkg}} ({{ver}}-1) unstable; urgency=medium\\n\\n  * Initial release.\\n\\n -- Placeholder <p@example.com>  Mon, 28 Dec 2026 00:00:00 +0000\\n",
  encoding="utf-8",
)
lic = args[args.index("--copyright") + 1] if "--copyright" in args else "blank"
(deb / "copyright").write_text(f"Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\\nLicense: {{lic}}\\n", encoding="utf-8")
# Emit dh_make boilerplate files that init-package.sh must strip.
(deb / "manpage.1.ex").write_text("example\\n", encoding="utf-8")
(deb / "watch.ex").write_text("example\\n", encoding="utf-8")
(deb / "README.Debian").write_text("example\\n", encoding="utf-8")
(deb / "README.source").write_text("example\\n", encoding="utf-8")
""",
    )
    _write_executable(
      self.fake_bin / "dch",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"dch args={{' '.join(args)}}\\n")
changelog_path = pathlib.Path("debian/changelog")
if "--create" in args and changelog_path.exists():
  sys.stderr.write("dch: fatal error: debian/changelog already exists\\n")
  sys.exit(1)
pkg = args[args.index("--package") + 1]
ver = args[args.index("--newversion") + 1]
dist = args[args.index("--distribution") + 1]
msg = args[-1]
name = os.environ.get("DEBFULLNAME", "")
email = os.environ.get("DEBEMAIL", "")
pathlib.Path("debian/changelog").write_text(
  f"{{pkg}} ({{ver}}) {{dist}}; urgency=medium\\n\\n  * {{msg}}\\n\\n -- {{name}} <{{email}}>  Mon, 28 Dec 2026 12:00:00 +0800\\n",
  encoding="utf-8",
)
""",
    )
    _write_executable(
      self.fake_bin / "dpkg",
      f"""#!{py}
import re, sys
if len(sys.argv) == 3 and sys.argv[1] == "--validate-version":
  sys.exit(0 if re.match(r"^([0-9]+:)?[0-9][A-Za-z0-9.+~:-]*$", sys.argv[2]) else 1)
sys.exit(1)
""",
    )
    _write_executable(
      self.fake_bin / "licensecheck",
      "#!/usr/bin/env bash\nprintf 'LICENSE: MIT\\n';\n",
    )
    _write_executable(
      self.fake_bin / "git",
      f"""#!{py}
import pathlib, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"git args={{' '.join(args)}}\\n")
if "config" in args:
  if "user.name" in args:
    print("Git User")
  elif "user.email" in args:
    print("git@example.com")
  sys.exit(0)
if "submodule" in args and "add" in args:
  repo = pathlib.Path(args[args.index("-C") + 1])
  target = repo / args[-1]
  target.mkdir(parents=True, exist_ok=True)
  (target / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\\n", encoding="utf-8")
  (target / "README.md").write_text("# Sample\\n", encoding="utf-8")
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

  def _run(self, args: List[str], extra_env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess[str]:
    env: Dict[str, str] = {
      "PATH": f"{self.fake_bin}:/usr/bin:/bin",
      "HOME": str(self.root),
      "TMPDIR": str(self.root),
    }
    if extra_env:
      env.update(extra_env)
    return subprocess.run(
      ["bash", str(self.workspace / "scripts/init-package.sh"), *args],
      cwd=str(self.workspace),
      env=env,
      capture_output=True,
      text=True,
      check=False,
    )

  def test_help_and_input_validation(self) -> None:
    help_res: subprocess.CompletedProcess[str] = self._run(["--help"])
    self.assertEqual(help_res.returncode, 0)
    self.assertIn("init-package.sh --package NAME", help_res.stdout)
    self.assertFalse(self.log_file.exists())

    bad_cases: List[Tuple[List[str], str]] = [
      ([], "--package"),
      (["--package", "Bad_Name", "--version", "1.0.0"], "--package"),
      (["--package", "mytool", "--version", "1.0.0-1"], "omit the Debian -1 revision"),
      (["--package", "mytool", "--version", "1.0.0", "--class", "weird"], "Invalid --class"),
      (["--package", "mytool", "--version", "1.0.0", "--license", "unknown"], "Unsupported --license"),
      (["--package", "mytool", "--version", "1.0.0", "--build-system", "bazel"], "Invalid --build-system"),
      (["--package", "mytool", "--version", "1.0.0", "--source-dir", "../escape"], "Invalid --source-dir"),
      (["--package", "mytool", "--version", "1.0.0", "--source-dir", "bad'dir"], "Invalid --source-dir"),
      (["--package", "mytool"], "Supply --version"),
    ]
    for args, expected in bad_cases:
      with self.subTest(args=args):
        res: subprocess.CompletedProcess[str] = self._run(args)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(expected, res.stderr)

  def test_rust_autodetect_mit_mapping_and_upstream_stays_clean(self) -> None:
    upstream: Path = self.workspace / "ripgrep/ripgrep"
    upstream.mkdir(parents=True)
    (upstream / "Cargo.toml").write_text('[package]\nname = "ripgrep"\nversion = "14.1.1"\n', encoding="utf-8")
    (upstream / "README.md").write_text("# ripgrep\n", encoding="utf-8")

    res: subprocess.CompletedProcess[str] = self._run(
      [
        "--package",
        "ripgrep",
        "--username",
        "Joe Maint",
        "--email",
        "joe@example.com",
        "--license",
        "mit",
      ],
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertIn("build-system=rust", res.stdout)
    self.assertIn("LICENSE: MIT", res.stdout)

    # Upstream directory must remain completely untouched (no debian/ created inside it).
    self.assertFalse((upstream / "debian").exists())

    deb_dir: Path = self.workspace / "ripgrep/debian"
    self.assertTrue(deb_dir.is_dir())
    self.assertFalse((deb_dir / "manpage.1.ex").exists())
    self.assertFalse((deb_dir / "README.Debian").exists())
    self.assertTrue(bool((deb_dir / "rules").stat().st_mode & stat.S_IXUSR))
    self.assertIn("Maintainer: Joe Maint <joe@example.com>\n", (deb_dir / "control").read_text(encoding="utf-8"))
    self.assertIn("Architecture: amd64 arm64\n", (deb_dir / "control").read_text(encoding="utf-8"))
    self.assertIn("ripgrep (14.1.1-1) UNRELEASED;", (deb_dir / "changelog").read_text(encoding="utf-8"))
    self.assertIn("License: expat", (deb_dir / "copyright").read_text(encoding="utf-8"))
    self.assertEqual((deb_dir / "ripgrep.docs").read_text(encoding="utf-8").strip(), "README.md")

    pkg_sh: str = (self.workspace / "ripgrep/package.sh").read_text(encoding="utf-8")
    self.assertIn("PKG_NAME='ripgrep';", pkg_sh)
    self.assertIn("PKG_LOCKFILES=(Cargo.lock);", pkg_sh)
    self.assertIn("PKG_BUILD_DEPS=(cargo rustc);", pkg_sh)
    self.assertNotIn("jq", pkg_sh)
    self.assertNotIn("pkg_smoke_test", pkg_sh)
    self.assertIn("PKG_AMD64_MARCH='x86-64-v3';", pkg_sh)
    self.assertIn("PKG_ARM64_MARCH='armv8.2-a+crypto';", pkg_sh)
    self.assertIn("pkg_prepare_build()", pkg_sh)
    self.assertTrue((self.workspace / "ripgrep/docs/debian-packaging.md").is_file())

    log_text: str = self.log_file.read_text(encoding="utf-8")
    self.assertIn("--copyright expat", log_text)
    self.assertIn("--single --createorig --yes", log_text)

    # Second run must refuse to overwrite existing packaging files.
    rerun: subprocess.CompletedProcess[str] = self._run(
      ["--package", "ripgrep", "--version", "14.1.1", "--username", "Joe Maint", "--email", "joe@example.com"],
    )
    self.assertNotEqual(rerun.returncode, 0)
    self.assertIn("Refusing to overwrite", rerun.stderr)

  def test_submodule_add_cmake_autodetect_and_indep_class(self) -> None:
    res: subprocess.CompletedProcess[str] = self._run(
      [
        "--package",
        "mycmake",
        "--source-dir",
        "src",
        "--version",
        "2.3.4",
        "--upstream-url",
        "https://github.com/example/mycmake.git",
        "--license",
        "apache",
        "--install-deps",
        "--ci",
      ],
    )
    self.assertEqual(res.returncode, 0, res.stderr)
    self.assertIn("build-system=cmake", res.stdout)
    log_text: str = self.log_file.read_text(encoding="utf-8")
    self.assertIn("sudo -n env DEBIAN_FRONTEND=noninteractive apt-get update", log_text)
    self.assertIn("dh-make", log_text)
    self.assertIn("submodule add -- https://github.com/example/mycmake.git mycmake/src", log_text)

    # Architecture-independent package using package.json version auto-detection.
    upstream_indep: Path = self.workspace / "myscripts/myscripts"
    upstream_indep.mkdir(parents=True)
    (upstream_indep / "package.json").write_text(json.dumps({"name": "myscripts", "version": "0.9.0"}), encoding="utf-8")
    res_indep: subprocess.CompletedProcess[str] = self._run(
      ["--package", "myscripts", "--class", "indep", "--build-system", "none"],
    )
    self.assertEqual(res_indep.returncode, 0, res_indep.stderr)
    self.assertIn("Architecture: all\n", (self.workspace / "myscripts/debian/control").read_text(encoding="utf-8"))
    indep_pkg_sh: str = (self.workspace / "myscripts/package.sh").read_text(encoding="utf-8")
    self.assertIn("PKG_ARCHITECTURES=(all);", indep_pkg_sh)
    self.assertNotIn("PKG_AMD64_MARCH", indep_pkg_sh)
    self.assertNotIn("PKG_ARM64_MARCH", indep_pkg_sh)


if __name__ == "__main__":
  unittest.main()
