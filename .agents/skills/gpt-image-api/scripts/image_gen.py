#!/usr/bin/env python3
"""GPT Image API for Codex. Apache-2.0. See LICENSE.

Modified by asv3nd3r from edxeth/imagegen-skill b834901a (scripts/image_gen.py).
Retains the size and option checks, batch preflight, numbered output and
result comparison. Replaces the transport and adds presets and usage-based cost estimates.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import math
import os
import re
import ssl
import struct
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

# Isolated Python (-I) omits this script's folder. Trust only the installed sibling.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import image_pricing as pricing
finally:
    sys.path.pop(0)

VERSION = "0.4.0"
DEFAULTS = Path(__file__).resolve().parents[1] / "references" / "presets.toml"
PERSONAL = Path.home() / ".config" / "gpt-image-api" / "config.toml"
MODELS = pricing.MODELS
EXTENDED_QUALITIES = {"low", "medium", "high", "auto", "xhigh", "max"}
FORMATS = {"png", "jpeg", "webp"}
EDGES = {"1K": 1024, "2K": 2048, "4K": 3840}
SIZE_MULTIPLE = 16
MAX_ASPECT_RATIO = 3
MAX_EDGE_PIXELS = 3840
MIN_TOTAL_PIXELS = 655_360
MAX_TOTAL_PIXELS = 8_294_400
MAX_RESPONSE = 192 * 1024 * 1024
MAX_INPUT = 14 * 1024 * 1024
MAX_IMAGES = 10
OPTIONS = {
    "model",
    "preset",
    "quality",
    "resolution",
    "ratio",
    "size",
    "format",
    "background",
    "compression",
    "complexity",
    "n",
}


class Problem(Exception):
    """Only controlled, non-secret text may reach the terminal."""


def require(condition, message):
    if not condition:
        raise Problem(message)


def choose(value, choices, label):
    require(
        isinstance(value, str) and value in choices,
        f"{label} must be one of {', '.join(sorted(choices))}.",
    )
    return value


def integer(value, low, high, label):
    require(
        type(value) is int and low <= value <= high,
        f"{label} must be an integer between {low} and {high}.",
    )
    return value


def read_file(path, limit):
    path = Path(path)
    require(path.is_file(), "Expected a local file. Check the input paths.")
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    require(0 < len(data) <= limit, f"Input is empty or exceeds {limit} bytes.")
    return data


def ratio_pair(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[1-9]\d{0,5}:[1-9]\d{0,5}", value),
        "Use an aspect ratio like 16:9.",
    )
    w, h = map(int, value.split(":"))
    require(max(w, h) <= MAX_ASPECT_RATIO * min(w, h), "Ratio must be between 1:3 and 3:1.")
    return w, h


def settings(path=None):
    config = tomllib.loads(read_file(DEFAULTS, 16384).decode("utf-8-sig"))
    if path or PERSONAL.exists():
        user = tomllib.loads(read_file(path or PERSONAL, 16384).decode("utf-8-sig"))
        require(user.keys() <= config.keys(), "Unknown preference. See presets.toml.")
        overrides = user.pop("presets", {})
        require(
            isinstance(overrides, dict) and overrides.keys() <= config["presets"].keys(),
            "Override draft, standard, pro or ultra only.",
        )
        for name, values in overrides.items():
            require(
                isinstance(values, dict) and values.keys() <= {"quality", "resolution"},
                "Each preset takes only quality and resolution.",
            )
            config["presets"][name].update(values)
        config.update(user)
    choose(config["auth_source"], {"env", "keychain"}, "auth_source")
    choose(config["model"], MODELS, "model")
    choose(config["preset"], config["presets"], "preset")
    choose(config["format"], FORMATS, "format")
    if config["ratio"] != "auto":
        ratio_pair(config["ratio"])
    for item in config["presets"].values():
        choose(item["quality"], EXTENDED_QUALITIES, "quality")
        choose(item["resolution"], EDGES, "resolution")
    return config


def _validate_size(size):
    if size == "auto":
        return size
    match = isinstance(size, str) and re.fullmatch(r"([1-9][0-9]{0,3})x([1-9][0-9]{0,3})", size)
    require(match, "Size must be auto or WIDTHxHEIGHT, for example 2048x1152.")
    width, height = int(match.group(1)), int(match.group(2))
    require(not (width % SIZE_MULTIPLE or height % SIZE_MULTIPLE), "Size must use multiples of 16.")
    require(max(width, height) <= MAX_EDGE_PIXELS, "Size edges must be at most 3840 pixels.")
    require(
        max(width, height) <= MAX_ASPECT_RATIO * min(width, height),
        "Size aspect ratio must be between 1:3 and 3:1.",
    )
    require(
        MIN_TOTAL_PIXELS <= width * height <= MAX_TOTAL_PIXELS,
        "Size must have between 655360 and 8294400 pixels.",
    )
    return size


def dimensions(resolution, ratio):
    """Prefer exact ratios unless they push the image far outside the tier."""
    w, h = ratio_pair(ratio)
    g = math.gcd(w, h)
    a, b = max(w, h) // g, min(w, h) // g
    target = EDGES[resolution] // SIZE_MULTIPLE
    area = SIZE_MULTIPLE**2
    low = math.ceil(math.sqrt(MIN_TOTAL_PIXELS / (area * a * b)))
    high = min(MAX_EDGE_PIXELS // (a * SIZE_MULTIPLE), math.isqrt(MAX_TOTAL_PIXELS // (area * a * b)))
    n = max(low, min(high, round(target / a)))
    feasible = min(
        math.sqrt(MAX_TOTAL_PIXELS * a / b) / SIZE_MULTIPLE,
        max(target, math.sqrt(MIN_TOTAL_PIXELS * a / b) / SIZE_MULTIPLE),
    )
    if low <= high and abs(n * a - feasible) <= feasible * 0.2:
        x, y = n * a, n * b
    else:
        # E.g. a camera sensor with an irreducible width of 4031.
        candidates = []
        for x in range(1, MAX_EDGE_PIXELS // SIZE_MULTIPLE + 1):
            y = round(x * b / a)
            if x <= 3 * y and MIN_TOTAL_PIXELS <= area * x * y <= MAX_TOTAL_PIXELS:
                candidates.append((abs(x - target), x, y))
        _, x, y = min(candidates)
    width, height = (x, y) if w >= h else (y, x)
    return _validate_size(f"{width * 16}x{height * 16}")


def pillow():
    try:
        from PIL import Image
    except ImportError:
        raise Problem("Install an up-to-date Pillow package in this Python environment.") from None
    return Image


def picture(raw):
    Image = pillow()
    try:
        with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as im:
            require(
                im.width * im.height <= 32_000_000 and not getattr(im, "is_animated", False),
                "Use a still image up to 32 megapixels.",
            )
            im.load()
            w, h = im.size
            if im.getexif().get(274, 1) in (5, 6, 7, 8):
                w, h = h, w
            alpha = (
                im.convert("RGBA").getchannel("A").getextrema()[0]
                if "A" in im.getbands() or "transparency" in im.info
                else 255
            )
            return im.format.lower(), (w, h), alpha
    except (OSError, ValueError, SyntaxError, struct.error, Image.DecompressionBombError):
        raise Problem("Cannot decode still PNG, JPEG or WebP data.") from None


def references(args):
    images = args.image
    require(1 <= len(images) <= 16, "Provide 1 to 16 local images.")
    files = {"images": [], "store": False}
    total = 0
    first = None
    overlay = args.mask or args.markup
    for index, path in enumerate(images + ([overlay] if overlay else [])):
        data = read_file(path, MAX_INPUT)
        total += len(data)
        require(total <= 32 * 1024 * 1024, "Combined edit inputs exceed 32 MiB.")
        fmt, size, alpha = picture(data)
        if index == 0:
            first = size
        item = {"image_url": f"data:image/{fmt};base64," + base64.b64encode(data).decode("ascii")}
        if index < len(images):
            files["images"].append(item)
        else:
            require(
                fmt == "png" and alpha == 0 and size == first,
                "Mask or markup needs transparent PNG pixels and the first image's size.",
            )
            files["mask" if args.mask else "markup"] = item
    return files, f"{first[0]}:{first[1]}"


@dataclass
class Job:
    endpoint: str
    preset: str
    payload: dict
    paths: list[Path]

    def summary(self):
        safe = {
            k: v for k, v in self.payload.items() if k not in {"images", "mask", "markup", "prompt"}
        }
        return dict(
            safe,
            preset=self.preset,
            endpoint=self.endpoint,
            inputs=len(self.payload.get("images", [])),
            outputs=[str(p) for p in self.paths],
        )


def build_job(config, options, prompt, out, files=None, source_ratio=None):
    require(
        isinstance(prompt, str) and 0 < len(prompt.strip()) <= 32000,
        "Supply a prompt of 1 to 32000 characters.",
    )
    preset = choose(options.get("preset", config["preset"]), config["presets"], "preset")
    profile = config["presets"][preset]
    model = choose(options.get("model", config["model"]), MODELS, "model")
    quality = choose(options.get("quality", profile["quality"]), EXTENDED_QUALITIES, "quality")
    fmt = choose(options.get("format", config["format"]), FORMATS, "format")
    bg = choose(options.get("background", "auto"), {"transparent", "opaque", "auto"}, "background")
    require(bg != "transparent" or fmt != "jpeg", "Transparency requires PNG or WebP.")
    n = integer(options.get("n", 1), 1, MAX_IMAGES, "n")
    if "size" in options:
        require(
            not {"ratio", "resolution"} & options.keys(), "Use either --size or --ratio/--resolution."
        )
        size = _validate_size(options["size"])
    else:
        ratio = options.get("ratio", source_ratio or config["ratio"])
        res = choose(options.get("resolution", profile["resolution"]), EDGES, "resolution")
        size = dimensions(res, "1:1" if ratio == "auto" else ratio)
    payload = {
        "prompt": prompt.strip(),
        "model": model,
        "quality": quality,
        "size": size,
        "n": n,
        "output_format": fmt,
        "background": bg,
    }
    if "complexity" in options:
        require(model.startswith("gpt-image-2.6-"), "Complexity requires GPT Image 2.6.")
        payload["complexity"] = choose(options["complexity"], {"low", "medium", "high"}, "complexity")
    if "compression" in options:
        require(fmt != "png", "Compression requires JPEG or WebP.")
        payload["output_compression"] = integer(options["compression"], 0, 100, "compression")
    if files:
        payload.update(files)
    path = Path(out)
    if not path.suffix:
        path = path.with_suffix("." + fmt)
    require(
        path.suffix.lower() in ({".jpeg", ".jpg"} if fmt == "jpeg" else {"." + fmt}),
        "Output extension must match the format. Omit it to use the preset.",
    )
    paths = (
        [path] if n == 1 else [path.with_name(f"{path.stem}-{i}{path.suffix}") for i in range(1, n + 1)]
    )
    return Job("/v1/images/edits" if files else "/v1/images/generations", preset, payload, paths)


def unique_keys(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate JSON field.")
    return dict(pairs)


def validate_output(path):
    # Fail on nonportable names before a paid request, including NTFS streams.
    for part in path.parts:
        if part in (path.anchor, ".", ".."):
            continue
        require(
            not re.search(r'[<>:"/\\|?*\x00-\x1f]', part)
            and not part.endswith((" ", "."))
            and not re.fullmatch(
                r"(?i)(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])",
                part.split(".")[0].rstrip(),
            )
            and len(part.encode("utf-8")) <= 255,
            "Invalid output name. Use portable file and directory names.",
        )
    require(not path.is_symlink() and not path.exists(), "Output already exists. Choose a fresh name.")


def plan(args, config):
    options = {k: v for k, v in vars(args).items() if k in OPTIONS and v is not None}
    jobs = []
    if args.command == "generate-batch":
        text = read_file(args.input, 1024 * 1024).decode("utf-8-sig")
        for line in text.splitlines():
            if not line.strip():
                continue
            row = json.loads(line, object_pairs_hook=unique_keys)
            require(
                isinstance(row, dict) and row.keys() <= OPTIONS | {"prompt", "out"},
                "Each line needs a JSON object with known generation fields only.",
            )
            filename = row.pop("out", f"image-{len(jobs) + 1:02}")
            require(
                isinstance(filename, str)
                and re.fullmatch(r"[\w-][\w.-]{0,100}", filename)
                and not filename.endswith("."),
                "Batch out must be a simple filename.",
            )
            prompt = row.pop("prompt", None)
            inherited = options.copy()
            if "size" in row:
                inherited.pop("ratio", None)
                inherited.pop("resolution", None)
            if {"ratio", "resolution"} & row.keys():
                inherited.pop("size", None)
            jobs.append(build_job(config, inherited | row, prompt, Path(args.out_dir) / filename))
            require(len(jobs) <= MAX_IMAGES, "Too many batch rows.")
        require(jobs, "Batch is empty.")
    else:
        prompt = (
            read_file(args.prompt_file, 160000).decode("utf-8-sig") if args.prompt_file else args.prompt
        )
        inputs = references(args) if args.command == "edit" else (None, None)
        jobs.append(build_job(config, options, prompt, args.out, *inputs))
    paths = [p for job in jobs for p in job.paths]
    require(len(paths) <= MAX_IMAGES, "At most 10 images per run, including variants.")
    seen = set()
    for path in paths:
        validate_output(path)
        if args.save_prompt:
            validate_output(path.with_suffix(path.suffix + ".json"))
        parent = path.parent
        while not parent.exists() and parent != parent.parent:
            require(not parent.is_symlink(), "Broken output path.")
            parent = parent.parent
        require(parent.is_dir() and os.access(parent, os.W_OK), "Output directory is unavailable.")
        key = str(path.resolve()).casefold()
        require(key not in seen, "Duplicate output path.")
        seen.add(key)
    return jobs


def post(job, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    connection = http.client.HTTPSConnection("api.openai.com", context=context, timeout=600)
    try:
        connection.request(
            "POST",
            job.endpoint,
            json.dumps(job.payload).encode("utf-8"),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            hint = {
                400: "Check image settings, inputs and content.",
                401: "Check the API key in the configured credential source.",
                403: "Check model permissions.",
                404: "Check model availability.",
                429: "Check quota and rate limits.",
            }
            raise Problem(
                f"OpenAI HTTP {response.status}. "
                + hint.get(response.status, "Check request status before retrying.")
            )
        data = response.read(MAX_RESPONSE + 1)
        require(len(data) <= MAX_RESPONSE, "Response exceeds 192 MiB.")
        return json.loads(data, object_pairs_hook=unique_keys)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise Problem("Network or response error. Check usage before retrying.") from None
    finally:
        connection.close()


def _write_file(data, path):
    # Exclusive creation also protects a file created while the request was running.
    target = path
    for number in range(2, 1002):
        try:
            with target.open("xb") as handle:
                handle.write(data)
            return target
        except FileExistsError:
            target = path.with_name(f"{path.stem}-{number}{path.suffix}")
    raise Problem("No free output filename.")


def result(job, response, save_prompt, cost):
    require(isinstance(response, dict), "Invalid API response.")
    data = response.get("data")
    require(isinstance(data, list) and 0 < len(data) <= MAX_IMAGES, "Missing or invalid image data.")
    counts = pricing.usage_fields(response.get("usage"))
    reported = {}
    warnings = []
    for field, allowed in (
        ("quality", EXTENDED_QUALITIES),
        ("output_format", FORMATS),
        ("background", {"auto", "transparent", "opaque"}),
        ("model", MODELS),
    ):
        value = response.get(field)
        if isinstance(value, str) and value in allowed:
            reported[field] = value
            if job.payload[field] not in ("auto", value):
                warnings.append(field)
    if len(data) != len(job.paths):
        warnings.append("count")
    for index, item in enumerate(data):
        require(
            isinstance(item, dict) and isinstance(item.get("b64_json"), str),
            "Expected base64 image data. Result URLs are disabled.",
        )
        try:
            raw = base64.b64decode(item["b64_json"], validate=True)
        except ValueError:
            raise Problem("Malformed image encoding.") from None
        fmt, (w, h), alpha = picture(raw)
        actual = f"{w}x{h}"
        path = job.paths[min(index, len(job.paths) - 1)]
        issues = warnings.copy()
        if fmt != job.payload["output_format"]:
            path = path.with_suffix("." + fmt)
            issues.append("format")
        if job.payload["size"] not in ("auto", actual):
            issues.append("size")
        if job.payload["background"] == "transparent" and alpha == 255:
            issues.append("missing transparency")
        path = _write_file(raw, path)
        record = {
            "path": str(path),
            "size": actual,
            "format": fmt,
            "transparent": alpha < 255,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "differs": issues,
        }
        print(json.dumps(record), flush=True)
        if save_prompt:
            meta = {
                "request": job.summary(),
                "prompt": job.payload["prompt"],
                "result": record,
                "reported": reported,
                "request_usage": counts,
                "estimated_cost": cost,
            }
            note = _write_file(
                json.dumps(meta, indent=2, ensure_ascii=False).encode("utf-8"),
                path.with_suffix(path.suffix + ".json"),
            )
            print(json.dumps({"metadata": str(note)}), flush=True)
    print(
        json.dumps({"reported": reported, "request_usage": counts, "estimated_cost": cost}), flush=True
    )


def parse(argv):
    parser = argparse.ArgumentParser(description="OpenAI Images API with personal presets.")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(required=True, dest="command")
    auth = sub.add_parser("auth", help="Check local credential access offline", allow_abbrev=False)
    check = auth.add_subparsers(dest="action", required=True).add_parser("check", allow_abbrev=False)
    check.add_argument("--config", type=Path, help="Use this TOML file instead of personal settings")
    prices = sub.add_parser(
        "pricing", help="Inspect standard rates without image generation", allow_abbrev=False
    )
    mode = prices.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Force one anonymous price check")
    mode.add_argument("--offline", action="store_true", help="Use cache or bundled rates only")
    cost = sub.add_parser("cost", help="Price a saved usage record offline", allow_abbrev=False)
    cost.add_argument("--usage", type=Path, required=True, help="Usage JSON or saved prompt record")
    cost.add_argument("--model", required=True, choices=sorted(MODELS))
    cost.add_argument("--operation", choices=("generate", "edit"), required=True)
    for command in ("presets", "generate", "edit", "generate-batch"):
        p = sub.add_parser(command, allow_abbrev=False)
        p.add_argument("--config", type=Path, help="Use this TOML file instead of personal settings")
        if command == "presets":
            continue
        p.add_argument("--preset", choices=["draft", "standard", "pro", "ultra"])
        p.add_argument("--model", choices=sorted(MODELS))
        p.add_argument("--quality", choices=sorted(EXTENDED_QUALITIES))
        p.add_argument("--resolution", type=str.upper, choices=sorted(EDGES))
        p.add_argument("--ratio", help="W:H, e.g. 16:9")
        p.add_argument("--size", help="Exact WIDTHxHEIGHT or auto")
        p.add_argument("--complexity", choices=["low", "medium", "high"])
        p.add_argument("--format", "--output-format", choices=sorted(FORMATS))
        p.add_argument("--compression", "--output-compression", type=int)
        p.add_argument("--background", choices=["auto", "opaque", "transparent"])
        p.add_argument("--n", type=int)
        p.add_argument("--dry-run", action="store_true", help="Validate offline and print a safe plan")
        p.add_argument(
            "--offline-pricing",
            action="store_true",
            help="Disable price lookups only. Image calls remain billable",
        )
        p.add_argument(
            "--save-prompt",
            action="store_true",
            help="Save private prompt and settings beside each output",
        )
        if command == "generate-batch":
            p.add_argument("--input", required=True, type=Path, help="JSONL jobs")
            p.add_argument("--out-dir", required=True, type=Path)
        else:
            inputs = p.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--prompt")
            inputs.add_argument("--prompt-file", type=Path)
            p.add_argument("--out", type=Path, default=Path("output/gpt-image-api/image"))
        if command == "edit":
            p.add_argument("--image", required=True, action="append", type=Path)
            overlay = p.add_mutually_exclusive_group()
            overlay.add_argument("--mask", type=Path)
            overlay.add_argument("--markup", type=Path)
    return parser.parse_args(argv)


def replay(args):
    """Reprice a single record without guessing fields dropped during sanitization."""
    obj = json.loads(
        read_file(args.usage, 512 * 1024).decode("utf-8-sig"), object_pairs_hook=unique_keys
    )
    require(isinstance(obj, dict), "Expected one JSON object.")
    require(not ("request_usage" in obj and "usage" in obj), "Supply a single usage record.")
    request = obj.get("request", {})
    reported = obj.get("reported", {})
    previous = obj.get("estimated_cost", {})
    require(all(isinstance(v, dict) for v in (request, reported, previous)), "Invalid saved metadata.")
    status = previous.get("status")
    if "estimated_cost" in obj:
        require(status in ("estimated", "range", "unavailable"), "Invalid saved estimate.")
    if status == "unavailable":
        # The original model or invalid counts may have been filtered out of this record.
        return {
            "status": "unavailable",
            "currency": "USD",
            "reason": "Saved usage could not be priced. Check the original model and usage.",
        }
    model = reported.get("model", obj.get("model", request.get("model")))
    for saved in (model, previous.get("model")):
        require(saved is None or saved == args.model, "Model conflicts with saved usage.")
    edit = args.operation == "edit"
    expected = "/v1/images/edits" if edit else "/v1/images/generations"
    require(
        request.get("endpoint", expected) == expected and (edit or status != "range"),
        "Operation conflicts with saved usage.",
    )
    usage = obj.get("request_usage", obj.get("usage", obj))
    return pricing.estimate(pricing.prices(offline=True), args.model, usage, edit=edit)


def credential(source):
    """Read one selected source. Never retry a denied read with a different account."""
    if source == "env":
        key = os.getenv("OPENAI_API_KEY", "").strip()
        require(re.fullmatch(r"[!-~]+", key), "Set OPENAI_API_KEY or configure macOS Keychain.")
        return key

    require(source == "keychain" and sys.platform == "darwin", "Keychain requires macOS.")
    try:
        result = subprocess.run(
            [
                "/usr/bin/security", "find-generic-password",
                "-s", "gpt-image-api", "-a", "OPENAI_API_KEY", "-w",
                str(Path.home() / "Library/Keychains/login.keychain-db"),
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={}, timeout=120, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Problem("Keychain lookup unavailable or timed out.") from None
    raw = result.stdout.rstrip(b"\r\n")
    require(
        result.returncode == 0 and re.fullmatch(rb"[!-~]+", raw),
        "Check login Keychain access and the gpt-image-api item for account OPENAI_API_KEY.",
    )
    return raw.decode("ascii")


def run(argv=None):
    args = parse(argv)
    if args.command == "pricing":
        info, rates = pricing.prices(offline=args.offline, force=args.refresh)
        print(
            json.dumps(
                {
                    "pricing": info,
                    "url": pricing.SOURCE,
                    "ttl_days": pricing.TTL // 86400,
                    "usd_per_million": rates,
                },
                indent=2,
            )
        )
        if args.refresh and info["source"] != "live":
            raise Problem("Refresh failed. The displayed rates are fallback values.")
        return
    if args.command == "cost":
        cost = replay(args)
        print(json.dumps({"estimated_cost": cost}))
        require(cost["status"] != "unavailable", "Cannot price the supplied usage.")
        return
    config = settings(args.config)
    if args.command == "auth":
        credential(config["auth_source"])
        print(json.dumps({"source": config["auth_source"], "readable": True}))
        return
    if args.command == "presets":
        print(json.dumps(config, indent=2))
        return
    jobs = plan(args, config)
    for job in jobs:
        print(json.dumps(job.summary()), flush=True)
    if args.dry_run:
        return
    require(
        os.getenv("OPENAI_BASE_URL", "").strip().rstrip("/") in ("", "https://api.openai.com/v1"),
        "Custom OPENAI_BASE_URL is unsupported. Check the intended provider.",
    )
    Image = pillow()
    Image.init()
    for job in jobs:
        require(
            job.payload["output_format"].upper() in Image.OPEN,
            "Pillow lacks a decoder for the requested output format.",
        )
    key = credential(config["auth_source"])
    for job in jobs:
        for path in job.paths:
            path.parent.mkdir(parents=True, exist_ok=True)
    snapshot = pricing.prices(offline=args.offline_pricing)
    costs = []
    try:
        for job in jobs:
            response = post(job, key)
            require(isinstance(response, dict), "Invalid API response.")
            cost = pricing.estimate(
                snapshot,
                response.get("model", job.payload["model"]),
                response.get("usage"),
                edit=args.command == "edit",
            )
            costs.append(cost)
            try:
                result(job, response, args.save_prompt, cost)
            except (Problem, OSError):
                # Even a malformed image or failed local save can be billable.
                print(json.dumps({"estimated_cost": cost}), flush=True)
                raise
            require(
                len(response["data"]) == len(job.paths),
                "Unexpected number of images. Check saved files.",
            )
    finally:
        if args.command == "generate-batch" and costs:
            print(json.dumps({"batch_cost": pricing.batch_total(costs, len(jobs))}), flush=True)


def main():
    try:
        run()
        return 0
    except Problem as exc:
        print(f"Error: {exc}", file=sys.stderr)
    except (ValueError, OSError, RuntimeError, RecursionError):
        print("Error: Check local files, UTF-8 encoding, TOML and JSONL syntax.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
