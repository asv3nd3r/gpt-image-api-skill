"""Verify an isolated directory and ZIP installation from a fresh working directory."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("builder", ROOT / "tools/build_zip.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class Install(unittest.TestCase):
    def test_only_command_is_executable(self):
        with ZipFile(BytesIO(builder.build())) as archive:
            scripts = [
                item.filename for item in archive.infolist() if (item.external_attr >> 16) & 0o111
            ]
            self.assertEqual(scripts, ["gpt-image-api/scripts/image_gen.py"])

    def test_codex_identity(self):
        header = (builder.SKILL / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
        self.assertIn("name: gpt-image-api", header.splitlines())
        ui = (builder.SKILL / "agents/openai.yaml").read_text(encoding="utf-8")
        self.assertIn('display_name: "GPT Image API"', ui)
        self.assertIn("$gpt-image-api ", ui)
        self.assertEqual(builder.ASSET, "gpt-image-api-skill.zip")

    def test_isolated_install(self):
        raw = builder.build()
        self.assertEqual(raw, builder.build())
        for channel in ("zip", "directory"):
            with self.subTest(channel=channel), tempfile.TemporaryDirectory(prefix="GPT Image ") as tmp:
                base = Path(tmp)
                dest = base / ".agents" / "skills"
                installed = dest / "gpt-image-api"
                if channel == "zip":
                    with ZipFile(BytesIO(raw)) as archive:
                        self.assertEqual(
                            archive.namelist(), ["gpt-image-api/" + f for f in builder.FILES]
                        )
                        archive.extractall(dest)
                else:
                    shutil.copytree(builder.SKILL, installed)
                for name in builder.FILES:
                    self.assertEqual(
                        (installed / name).read_bytes(), (builder.SKILL / name).read_bytes()
                    )
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k.upper() in {"SYSTEMROOT", "PATH", "TEMP", "TMP"}
                }
                env.update(HOME=tmp, USERPROFILE=tmp)

                def command(*args, installed=installed, base=base, env=env):
                    return subprocess.run(
                        [sys.executable, "-IB", str(installed / "scripts" / "image_gen.py"), *args],
                        cwd=base,
                        capture_output=True,
                        env=env,
                        timeout=20,
                        text=True,
                        check=False,
                    )

                self.assertEqual(command("--version").stdout.strip(), "0.4.0")
                self.assertEqual(command("auth", "check").returncode, 1)
                env["OPENAI_API_KEY"] = "synthetic-credential"
                check = command("auth", "check")
                self.assertEqual(check.returncode, 0)
                self.assertEqual(json.loads(check.stdout), {"source": "env", "readable": True})
                self.assertEqual(check.stderr, "")
                del env["OPENAI_API_KEY"]
                prices = json.loads(command("pricing", "--offline").stdout)
                self.assertEqual(prices["pricing"]["source"], "bundled")
                self.assertEqual(prices["ttl_days"], 7)
                flags = ["generate", "--prompt", "blue ceramic camera", "--ratio", "16:9"]
                plan = command(*flags, "--dry-run")
                self.assertEqual(plan.returncode, 0, plan.stderr)
                self.assertEqual(json.loads(plan.stdout)["size"], "2048x1152")
                self.assertEqual(
                    Path(json.loads(plan.stdout)["outputs"][0]).as_posix(),
                    "output/gpt-image-api/image.png",
                )
                rejected = command(*flags, "--size", "auto", "--dry-run")
                self.assertNotEqual(rejected.returncode, 0)
                self.assertIn("either", rejected.stderr)
                self.assertEqual(command(*flags).returncode, 1)
                self.assertFalse((base / "output").exists())
                self.assertEqual(
                    sorted(
                        p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file()
                    ),
                    builder.FILES,
                )
