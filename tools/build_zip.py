"""Build the same install distribution as Skill Publisher 0.8.0."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents" / "skills" / "gpt-image-api"
ASSET = "gpt-image-api-skill.zip"
FILES = sorted(
    (
        "SKILL.md",
        "LICENSE",
        "agents/openai.yaml",
        "scripts/image_gen.py",
        "scripts/image_pricing.py",
        "references/cli.md",
        "references/presets.toml",
    )
)


def build():
    found = []
    for entry in SKILL.rglob("*"):
        if entry.is_symlink() or getattr(entry.lstat(), "st_file_attributes", 0) & 1024:
            raise ValueError("Link in skill directory")
        if not entry.is_dir():
            found.append(entry.relative_to(SKILL).as_posix())
    if sorted(found) != FILES:
        raise ValueError("Install inventory changed")
    if (ROOT / "LICENSE").read_bytes() != (SKILL / "LICENSE").read_bytes():
        raise ValueError("Mismatched licenses")
    buffer = BytesIO()
    with ZipFile(buffer, "w") as out:
        for name in FILES:
            body = (SKILL / name).read_bytes()
            if not body:
                raise ValueError("Empty file")
            member = ZipInfo("gpt-image-api/" + name)
            member.create_system = 3
            executable = name.startswith("scripts/") and body.startswith(b"#!")
            member.external_attr = (0o100755 if executable else 0o100644) << 16
            out.writestr(member, body, compress_type=ZIP_STORED)
    return buffer.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    data = build()
    with ZipFile(BytesIO(data)) as archive:
        if archive.namelist() != ["gpt-image-api/" + name for name in FILES]:
            raise SystemExit("Unexpected archive layout")
        if any(member.compress_type != ZIP_STORED for member in archive.infolist()):
            raise SystemExit("Expected ZIP_STORED for every file")
    if parser.parse_args().check:
        if build() != data:
            raise SystemExit("Build mismatch")
    else:
        with open(ASSET, "xb") as asset:
            asset.write(data)
    print(sha256(data).hexdigest(), ASSET)
