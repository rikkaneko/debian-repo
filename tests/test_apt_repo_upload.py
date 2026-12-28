from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple


REPO_ROOT: Path = Path(__file__).resolve().parent.parent
UPLOAD_SCRIPT: Path = REPO_ROOT / "scripts/update-apt-repo.sh"
FINGERPRINT_A: str = "0123456789ABCDEF0123456789ABCDEF01234567"
FINGERPRINT_B: str = "FEDCBA9876543210FEDCBA9876543210FEDCBA98"


def _write_executable(path: Path, content: str) -> None:
  """Write a script file and mark it executable for isolated fake-tool shims."""
  path.write_text(content, encoding="utf-8")
  path.chmod(0o755)


def _make_fake_deb(path: Path, package: str, version: str, arch: str) -> None:
  """Create a fake .deb metadata file consumed by fake dpkg-deb."""
  path.write_text(
    json.dumps({"Package": package, "Version": version, "Architecture": arch}, sort_keys=True),
    encoding="utf-8",
  )


class TestAptRepoHelperAndUpload(unittest.TestCase):
  """Exercise unified scripts/update-apt-repo.sh across multiple packages, SignWith, and uploads."""

  def setUp(self) -> None:
    self.temp_dir: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory(prefix="debrepo-apt-test-")
    self.root: Path = Path(self.temp_dir.name)
    self.fake_bin: Path = self.root / "fake-bin"
    self.log_file: Path = self.root / "transport.log"
    self.fake_bin.mkdir()
    self._install_fake_tools()

  def tearDown(self) -> None:
    self.temp_dir.cleanup()

  def _install_fake_tools(self) -> None:
    """Provide simulated reprepro/gpg/gpgv/dpkg/rsync/ssh/aws boundaries."""
    py: str = shutil.which("python3") or "/usr/bin/python3"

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
      self.fake_bin / "dpkg-deb",
      f"""#!{py}
import json, pathlib, sys
data = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
print(data.get(sys.argv[3], ""))
""",
    )
    _write_executable(
      self.fake_bin / "gpg",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
avail = os.environ.get("FAKE_GPG_KEY", {FINGERPRINT_A!r}).upper()
if "--list-secret-keys" in args:
  if args[-1].upper() == avail:
    print(f"fpr:::::::::{{avail}}:")
  sys.exit(0)
if "--detach-sign" in args:
  pathlib.Path(args[args.index("--output") + 1]).write_text("sig\\n", encoding="utf-8")
  sys.exit(0)
if "--export" in args:
  sys.stdout.write(f"KEY:{{avail}}\\n")
  sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
      self.fake_bin / "gpgv",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
if os.environ.get("FAKE_FAIL_GPGV") == "1":
  sys.exit(1)
if "--output" in args:
  out_path = pathlib.Path(args[args.index("--output") + 1])
  in_release = pathlib.Path(args[-1]).read_text(encoding="utf-8")
  lines = [line for line in in_release.splitlines(keepends=True) if not line.startswith("-----")]
  out_path.write_text("".join(lines), encoding="utf-8")
sys.exit(0)
""",
    )
    _write_executable(
      self.fake_bin / "reprepro",
      f"""#!{py}
import hashlib, json, pathlib, shutil, sys
args = sys.argv[1:]
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"reprepro {{' '.join(args)}}\\n")
outdir = pathlib.Path(args[args.index("--outdir") + 1])
if "includedeb" in args:
  deb = pathlib.Path(args[args.index("includedeb") + 2])
  meta = json.loads(deb.read_text(encoding="utf-8"))
  pkg = meta["Package"]
  pool = outdir / f"pool/main/{{pkg[0]}}/{{pkg}}"
  pool.mkdir(parents=True, exist_ok=True)
  shutil.copy2(deb, pool / deb.name)
  sys.exit(0)
if "export" in args:
  basedir = pathlib.Path(args[args.index("--basedir") + 1])
  sign_with = [line for line in (basedir / "conf/distributions").read_text(encoding="utf-8").splitlines() if line.startswith("SignWith:")]
  with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
    fh.write(f"export-sign-with {{sign_with[0] if sign_with else ''}}\\n")
  dist = outdir / "dists/trixie"
  amd64 = dist / "main/binary-amd64"
  amd64.mkdir(parents=True, exist_ok=True)
  pkg_index = amd64 / "Packages"
  pkg_bytes = b"Package: pnpm\\nVersion: 12.30.1-1\\n"
  pkg_index.write_bytes(pkg_bytes)
  digest = hashlib.sha256(pkg_bytes).hexdigest()
  release_text = f"Codename: trixie\\nSHA256:\\n {{digest}} {{len(pkg_bytes)}} main/binary-amd64/Packages\\n"
  (dist / "Release").write_text(release_text, encoding="utf-8")
  (dist / "Release.gpg").write_text("detached-sig\\n", encoding="utf-8")
  (dist / "InRelease").write_text(f"-----BEGIN PGP SIGNED MESSAGE-----\\n{{release_text}}-----END PGP SIGNATURE-----\\n", encoding="utf-8")
  sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
      self.fake_bin / "rsync",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
if args == ["--version"]:
  print(f"rsync  version {{os.environ.get('FAKE_RSYNC_VERSION', '3.2.7')}}  protocol version 31")
  sys.exit(0)
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"rsync {{' '.join(args)}}\\n")
fail_on = os.environ.get("FAKE_RSYNC_FAIL_ON", "")
if fail_on and any(fail_on in a for a in args):
  sys.exit(23)
sys.exit(0)
""",
    )
    _write_executable(self.fake_bin / "ssh", "#!/usr/bin/env bash\nexit 0;\n")
    _write_executable(
      self.fake_bin / "aws",
      f"""#!{py}
import os, pathlib, sys
args = sys.argv[1:]
if args == ["--version"]:
  print(f"aws-cli/{{os.environ.get('FAKE_AWS_VERSION', '2.17.0')}} Python/3.12")
  sys.exit(0)
with pathlib.Path({str(self.log_file)!r}).open("a", encoding="utf-8") as fh:
  fh.write(f"aws {{' '.join(args)}}\\n")
fail_on = os.environ.get("FAKE_AWS_FAIL_ON", "")
if fail_on and any(fail_on in a for a in args):
  sys.exit(1)
sys.exit(0)
""",
    )

  def _run(self, args: List[str], extra_env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess[str]:
    env: Dict[str, str] = {"PATH": f"{self.fake_bin}:/usr/bin:/bin", "HOME": str(self.root)}
    if extra_env:
      env.update(extra_env)
    return subprocess.run(
      ["bash", str(UPLOAD_SCRIPT), *args],
      cwd=str(self.root),
      env=env,
      capture_output=True,
      text=True,
      check=False,
    )

  def _init_signed_repo(self, repo_dir: Path, description: Optional[str] = None) -> None:
    """Create a valid signed repository fixture with real SHA256 Release entries."""
    cmd: List[str] = [
      "init",
      "--repo-dir",
      str(repo_dir),
      "--signing-key",
      FINGERPRINT_A,
      "--origin",
      "Example Ops",
      "--label",
      "Example Packages",
    ]
    if description is not None:
      cmd.extend(["--description", description])
    res: subprocess.CompletedProcess[str] = self._run(cmd)
    self.assertEqual(res.returncode, 0, res.stderr)
    (repo_dir / "public/unrelated.txt").write_text("ignore me\n", encoding="utf-8")
    if self.log_file.exists():
      self.log_file.unlink()

  def test_help_init_and_multi_package_import(self) -> None:
    help_res: subprocess.CompletedProcess[str] = self._run(["--help"])
    self.assertEqual(help_res.returncode, 0)
    self.assertIn("DEBREPO_UPLOAD_METHOD", help_res.stdout)

    repo_dir: Path = self.root / "apt-repo"
    init_res: subprocess.CompletedProcess[str] = self._run(
      [
        "init",
        "--repo-dir",
        str(repo_dir),
        "--signing-key",
        FINGERPRINT_A,
        "--origin",
        "Org",
        "--label",
        "Label",
      ],
      extra_env={"DEBREPO_UPLOAD_METHOD": "s3", "DEBREPO_UPLOAD_DESTINATION": "s3://bucket/debian/"},
    )
    self.assertEqual(init_res.returncode, 0, init_res.stderr)
    self.assertIn("Description: Packages for Debian 13\n", (repo_dir / "conf/distributions").read_text(encoding="utf-8"))
    self.assertEqual(stat.S_IMODE((repo_dir / "conf").stat().st_mode), 0o700)
    self.assertEqual(stat.S_IMODE((repo_dir / "db").stat().st_mode), 0o700)
    self.assertFalse((repo_dir / ".apt-repo-update.lock").exists())

    # Import pnpm (amd64+arm64), then podlet (amd64+arm64), then an Architecture: all package into the SAME repo.
    pnpm_amd64: Path = self.root / "pnpm_12.30.1-1_amd64.deb"
    pnpm_arm64: Path = self.root / "pnpm_12.30.1-1_arm64.deb"
    podlet_amd64: Path = self.root / "podlet_0.3.2-1_amd64.deb"
    all_pkg: Path = self.root / "hello-script_1.0.0-1_all.deb"
    _make_fake_deb(pnpm_amd64, "pnpm", "12.30.1-1", "amd64")
    _make_fake_deb(pnpm_arm64, "pnpm", "12.30.1-1", "arm64")
    _make_fake_deb(podlet_amd64, "podlet", "0.3.2-1", "amd64")
    _make_fake_deb(all_pkg, "hello-script", "1.0.0-1", "all")

    for args in (
      ["import", "--repo-dir", str(repo_dir), "--package", "pnpm", "--", str(pnpm_amd64), str(pnpm_arm64)],
      ["import", "--repo-dir", str(repo_dir), "--", str(podlet_amd64)],
      ["import", "--repo-dir", str(repo_dir), "--", str(all_pkg)],
    ):
      res: subprocess.CompletedProcess[str] = self._run(args)
      self.assertEqual(res.returncode, 0, res.stderr)

    # Reject mismatched --package filter, mixed-package batch, and combining all with amd64.
    bad_batches: List[Tuple[List[str], str]] = [
      (["import", "--repo-dir", str(repo_dir), "--package", "pnpm", "--", str(podlet_amd64)], "Expected pnpm package"),
      (["import", "--repo-dir", str(repo_dir), "--", str(pnpm_amd64), str(podlet_amd64)], "Expected pnpm package"),
      (["import", "--repo-dir", str(repo_dir), "--", str(all_pkg), str(pnpm_amd64)], "single-package batch"),
    ]
    for args, expected in bad_batches:
      with self.subTest(args=args):
        res_bad: subprocess.CompletedProcess[str] = self._run(args)
        self.assertNotEqual(res_bad.returncode, 0)
        self.assertIn(expected, res_bad.stderr)

  def test_import_signwith_normalization_and_override(self) -> None:
    repo_dir: Path = self.root / "signwith-repo"
    self._init_signed_repo(repo_dir, description="Custom Debian 13 Repo")
    conf_path: Path = repo_dir / "conf/distributions"
    self.assertIn("Description: Custom Debian 13 Repo\n", conf_path.read_text(encoding="utf-8"))

    deb_amd64: Path = self.root / "podlet_0.3.2-1_amd64.deb"
    _make_fake_deb(deb_amd64, "podlet", "0.3.2-1", "amd64")
    conf_path.write_text(
      conf_path.read_text(encoding="utf-8").replace(f"SignWith: {FINGERPRINT_A}", f"SignWith: 0x{FINGERPRINT_A.lower()}  "),
      encoding="utf-8",
    )

    default_res: subprocess.CompletedProcess[str] = self._run(
      ["import", "--repo-dir", str(repo_dir), "--", str(deb_amd64)],
    )
    self.assertEqual(default_res.returncode, 0, default_res.stderr)

    mismatch_res: subprocess.CompletedProcess[str] = self._run(
      ["import", "--repo-dir", str(repo_dir), "--signing-key", FINGERPRINT_B, "--", str(deb_amd64)],
    )
    self.assertNotEqual(mismatch_res.returncode, 0)
    self.assertIn("--override-signing-key", mismatch_res.stderr)

    override_res: subprocess.CompletedProcess[str] = self._run(
      [
        "import",
        "--repo-dir",
        str(repo_dir),
        "--signing-key",
        FINGERPRINT_B.lower(),
        "--override-signing-key",
        "--",
        str(deb_amd64),
      ],
      extra_env={"FAKE_GPG_KEY": FINGERPRINT_B},
    )
    self.assertEqual(override_res.returncode, 0, override_res.stderr)
    self.assertIn(f"SignWith: {FINGERPRINT_B}\n", conf_path.read_text(encoding="utf-8"))
    self.assertEqual(
      (repo_dir / "public/archive-keyring.gpg").read_text(encoding="utf-8"),
      f"KEY:{FINGERPRINT_B}\n",
    )

  def test_upload_validation_integrity_and_phased_transports(self) -> None:
    repo_dir: Path = self.root / "repo-upload"
    self._init_signed_repo(repo_dir)

    # Validation edge cases.
    bad_cases: List[Tuple[List[str], Dict[str, str], str]] = [
      (["upload", "--repo-dir", str(repo_dir), "--upload-method", "ftp", "--destination", "x"], {}, "rsync|s3"),
      (["upload", "--repo-dir", str(repo_dir), "--upload-method", "rsync", "--destination", "host:/"], {}, "non-root"),
      (["upload", "--repo-dir", str(repo_dir), "--upload-method", "s3", "--destination", "s3://bucket/debian/"], {"FAKE_AWS_VERSION": "1.32.0"}, "AWS CLI v2"),
      (["upload", "--repo-dir", str(repo_dir), "--upload-method", "s3", "--destination", "s3://bucket/debian/"], {"DEBREPO_UPLOAD_DRY_RUN": "invalid"}, "Invalid upload dry-run"),
    ]
    for args, extra_env, expected in bad_cases:
      with self.subTest(args=args):
        res: subprocess.CompletedProcess[str] = self._run(args, extra_env=extra_env)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(expected, res.stderr)

    # Phased rsync dry-run and failure short-circuiting.
    res_rsync: subprocess.CompletedProcess[str] = self._run(
      [
        "upload",
        "--repo-dir",
        str(repo_dir),
        "--upload-method",
        "rsync",
        "--destination",
        "ops@apt.example.com:/srv/www/debian///",
        "--dry-run",
      ],
    )
    self.assertEqual(res_rsync.returncode, 0, res_rsync.stderr)
    rsync_calls: List[str] = [line for line in self.log_file.read_text(encoding="utf-8").splitlines() if line.startswith("rsync ")]
    self.assertEqual(len(rsync_calls), 6)
    self.assertTrue(rsync_calls[5].endswith("dists/trixie/InRelease"))
    self.assertFalse((repo_dir / ".apt-repo-update.lock").exists())

    self.log_file.unlink()
    res_fail: subprocess.CompletedProcess[str] = self._run(
      ["upload", "--repo-dir", str(repo_dir), "--upload-method", "rsync", "--destination", "ops@apt.example.com:/srv/www/debian/"],
      extra_env={"FAKE_RSYNC_FAIL_ON": "/indexes/dists/"},
    )
    self.assertNotEqual(res_fail.returncode, 0)
    self.assertEqual(len([line for line in self.log_file.read_text(encoding="utf-8").splitlines() if line.startswith("rsync ")]), 3)
    self.assertFalse((repo_dir / ".apt-repo-update.lock").exists())

    # Phased S3 upload with DEBREPO_* environment precedence.
    self.log_file.unlink()
    res_s3: subprocess.CompletedProcess[str] = self._run(
      ["upload", "--aws-region", "eu-west-1"],
      extra_env={
        "DEBREPO_REPO_DIR": str(repo_dir),
        "DEBREPO_UPLOAD_METHOD": "s3",
        "DEBREPO_UPLOAD_DESTINATION": "s3://my-linux-packages/debian",
        "DEBREPO_AWS_PROFILE": "packages",
        "DEBREPO_AWS_REGION": "us-east-1",
        "DEBREPO_S3_ENDPOINT_URL": "https://objects.example.com",
        "DEBREPO_UPLOAD_DRY_RUN": "0",
      },
    )
    self.assertEqual(res_s3.returncode, 0, res_s3.stderr)
    aws_calls: List[str] = [line for line in self.log_file.read_text(encoding="utf-8").splitlines() if line.startswith("aws ")]
    self.assertEqual(len(aws_calls), 6)
    self.assertIn("--profile packages --region eu-west-1 --endpoint-url https://objects.example.com", aws_calls[0])
    self.assertIn("dists/trixie/InRelease ", aws_calls[5])

    # Symlink and tampered index checks must fail before any transport runs.
    repo_tamper: Path = self.root / "repo-tamper"
    self._init_signed_repo(repo_tamper)
    (repo_tamper / "public/dists/trixie/main/binary-amd64/Packages").write_text("TAMPERED", encoding="utf-8")
    res_tamper: subprocess.CompletedProcess[str] = self._run(
      ["upload", "--repo-dir", str(repo_tamper), "--upload-method", "s3", "--destination", "s3://bucket/debian/"],
    )
    self.assertNotEqual(res_tamper.returncode, 0)
    self.assertIn("size/checksum mismatch", res_tamper.stderr)

    repo_trav: Path = self.root / "repo-trav"
    self._init_signed_repo(repo_trav)
    bad_hash: str = hashlib.sha256(b"x").hexdigest()
    bad_rel: str = f"Codename: trixie\nSHA256:\n {bad_hash} 1 ../escape\n"
    (repo_trav / "public/dists/trixie/Release").write_text(bad_rel, encoding="utf-8")
    (repo_trav / "public/dists/trixie/InRelease").write_text(
      f"-----BEGIN PGP SIGNED MESSAGE-----\n{bad_rel}-----END PGP SIGNATURE-----\n",
      encoding="utf-8",
    )
    res_trav: subprocess.CompletedProcess[str] = self._run(
      ["upload", "--repo-dir", str(repo_trav), "--upload-method", "s3", "--destination", "s3://bucket/debian/"],
    )
    self.assertNotEqual(res_trav.returncode, 0)
    self.assertIn("Invalid or unsafe SHA256 index entry", res_trav.stderr)


if __name__ == "__main__":
  unittest.main()
