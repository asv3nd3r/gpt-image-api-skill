"""Standard list prices for the direct OpenAI Images API. No credentials or image data."""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

MODELS = {f"gpt-image-{version}-{name}" for version in ("2.5", "2.6") for name in ("sunburst", "flare")}
SOURCE = "https://developers.openai.com/api/docs/pricing.md"
CACHE = Path.home() / ".cache" / "gpt-image-api" / "pricing.json"
TTL = 7 * 86400
RETRY_AFTER = 6 * 3600
LIMIT = 1024 * 1024
BUNDLED_DATE = "2026-12-20"
UNSPLIT_EDIT = "Edit input lacks a text/image split."
BASE = {
    "text_input": "5",
    "image_input": "8",
    "image_output": "30",
    "cached_text": "1.25",
    "cached_image": "2",
}
FALLBACK = {model: BASE.copy() for model in sorted(MODELS)}


def check(ok):
    if not ok:
        raise ValueError("Invalid pricing or usage data")


def validate(rates):
    check(isinstance(rates, dict) and rates.keys() == MODELS)
    for row in rates.values():
        check(isinstance(row, dict) and row.keys() == BASE.keys())
        for price in row.values():
            check(
                isinstance(price, str)
                and re.fullmatch(r"(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,6})?", price)
            )
            check(0 < Decimal(price) <= 1000)
        for kind in ("text", "image"):
            check(Decimal(row["cached_" + kind]) <= Decimal(row[kind + "_input"]))
    return rates


def parse_markdown(text):
    """Accept only the complete Images / Standard table, never the Batch table."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    anchor = '<a id="image-generation"></a>'
    check(lines.count(anchor) == 1)
    table = lines[lines.index(anchor) + 1 :]
    check(table[:4] == ["Images", "Speed", "Standard", "### Grouped Pricing Table data"])
    check(len(table) >= 6)
    check(
        [v.strip() for v in table[4].strip("|").split("|")]
        == ["Model", "Modality", "Input", "Output", "Cached input"]
    )
    check(re.fullmatch(r"\|(?:\s*:?-{3,}:?\s*\|){5}", table[5]))
    check(
        "Prices per 1M tokens unless noted."
        in lines[max(0, lines.index(anchor) - 5) : lines.index(anchor)]
    )
    rates = {}
    for line in table[6:]:
        if not line.startswith("|"):
            break
        cols = [v.strip() for v in line[1:-1].split("|")]
        check(line.endswith("|") and len(cols) == 5)
        model, kind, incoming, outgoing, cached = cols
        if model not in MODELS:
            continue
        check(kind in ("Text", "Image") and incoming.startswith("$") and cached.startswith("$"))
        row = rates.setdefault(model, {})
        key = kind.lower()
        check(key + "_input" not in row)
        row[key + "_input"] = incoming[1:]
        row["cached_" + key] = cached[1:]
        if kind == "Image":
            check(outgoing.startswith("$"))
            row["image_output"] = outgoing[1:]
        else:
            check(outgoing == "-")
    return validate(rates)


def fetch():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    with closing(
        http.client.HTTPSConnection("developers.openai.com", timeout=4, context=context)
    ) as conn:
        conn.request("GET", "/api/docs/pricing.md", headers={"Accept": "text/markdown"})
        response = conn.getresponse()
        check(response.status == 200)
        check(
            response.getheader("Content-Type", "").split(";")[0].strip()
            in ("text/markdown", "text/plain")
        )
        raw = response.read(LIMIT + 1)
        check(len(raw) <= LIMIT)
        return parse_markdown(raw.decode("utf-8-sig"))


def atomic_write(path, record):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            name = Path(temp.name)
            temp.write(json.dumps(record, sort_keys=True).encode("utf-8"))
        os.replace(name, path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def distinct(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs))
    return obj


def load_cache(now):
    try:
        check(CACHE.is_file() and not CACHE.is_symlink())
        with CACHE.open("rb") as src:
            raw = src.read(16385)
        check(len(raw) <= 16384)
        obj = json.loads(raw, object_pairs_hook=distinct)
        check(isinstance(obj, dict) and obj.get("source") == SOURCE)
        check(type(obj.get("schema")) is int and obj["schema"] == 1)
        stamp = obj.get("checked")
        check(type(stamp) is int and 0 < stamp <= now)
        return stamp, validate(obj.get("rates"))
    except (OSError, ValueError, RecursionError):
        return 0, FALLBACK


def prices(*, offline=False, force=False):
    """One lookup per run. A failed check never changes the last good snapshot."""
    now = int(time.time())
    stamp, rates = load_cache(now)
    origin = "cache" if stamp else "bundled"
    retry = CACHE.with_suffix(".retry")
    warning = None
    if not offline and (force or not stamp or now - stamp >= TTL):
        try:
            recent_failure = 0 <= now - int(retry.stat().st_mtime) < RETRY_AFTER
        except OSError:
            recent_failure = False
        if recent_failure and not force:
            warning = "Previous price refresh failed. Retry deferred for up to six hours."
        else:
            try:
                fresh = fetch()
            except (OSError, http.client.HTTPException, ValueError, OverflowError, RecursionError):
                warning = "Could not verify current prices. Using last available rates."
                try:
                    atomic_write(retry, {"failed": now})
                except OSError:
                    warning += " Retry time not saved."
            else:
                origin, stamp, rates = "live", now, fresh
                try:
                    atomic_write(CACHE, {"schema": 1, "source": SOURCE, "checked": now, "rates": rates})
                    retry.unlink(missing_ok=True)
                except OSError:
                    warning = "Using verified prices, but could not persist cache state."
    date = datetime.fromtimestamp(stamp, UTC).date().isoformat() if stamp else BUNDLED_DATE
    info = {
        "source": origin,
        "checked_utc": date,
        "tier": "standard",
        "stale": not stamp or now - stamp >= TTL,
    }
    if warning or info["stale"]:
        info["warning"] = warning or "Offline estimate using unrefreshed prices."
    return info, rates


def valid_count(value):
    return type(value) is int and 0 <= value <= 10**9


def usage_fields(usage):
    """Keep token counts only. Never echo arbitrary service response fields."""
    if not isinstance(usage, dict):
        return {}
    fields = {
        key: usage[key]
        for key in ("input_tokens", "output_tokens", "total_tokens")
        if valid_count(usage.get(key))
    }
    for key in ("input_tokens_details", "output_tokens_details"):
        raw = usage.get(key)
        if not isinstance(raw, dict):
            continue
        details = {
            k: raw[k]
            for k in ("text_tokens", "image_tokens", "cached_tokens")
            if valid_count(raw.get(k))
        }
        split = raw.get("cached_tokens_details")
        if isinstance(split, dict):
            details["cached_tokens_details"] = {
                k: split[k] for k in ("text_tokens", "image_tokens") if valid_count(split.get(k))
            }
        fields[key] = details
    return fields


def usd(amount):
    """Exact dollar string, with at least six fractional digits."""
    whole, _, fraction = format(amount, "f").partition(".")
    return whole + "." + fraction.rstrip("0").ljust(6, "0")


def breakdown(usage, model, edit):
    incoming, outgoing = usage["input_tokens"], usage["output_tokens"]
    check(valid_count(incoming) and valid_count(outgoing) and outgoing > 0)
    if "total_tokens" in usage:
        check(valid_count(usage["total_tokens"]) and usage["total_tokens"] == incoming + outgoing)
    out_details = usage.get("output_tokens_details", {})
    check(isinstance(out_details, dict))
    for key, expected in (("text_tokens", 0), ("image_tokens", outgoing)):
        count = out_details.get(key, expected)
        check(valid_count(count) and count == expected)
    detail = usage.get("input_tokens_details", {})
    check(isinstance(detail, dict))
    text = detail.get("text_tokens")
    image = detail.get("image_tokens")
    for k in ("text_tokens", "image_tokens"):
        if k in detail:
            check(valid_count(detail[k]) and detail[k] <= incoming)
    if image is not None and text is not None:
        check(image + text == incoming)
    elif image is not None:
        text = incoming - image
    elif text is not None:
        image = incoming - text
    elif not edit or incoming == 0:
        text, image = incoming, 0
    cached = detail.get("cached_tokens", 0)
    check(valid_count(cached) and cached <= incoming)
    split = detail.get("cached_tokens_details")
    ct = ci = 0
    if "cached_tokens_details" in detail:
        check(isinstance(split, dict))
        ct, ci = split.get("text_tokens"), split.get("image_tokens")
        check(valid_count(ct) and valid_count(ci))
        if "cached_tokens" in detail:
            check(ct + ci == cached)
        cached = ct + ci
    elif cached:
        # A combined count is only attributable for single-modality or fully cached input.
        if image == 0:
            ct = cached
        elif text == 0:
            ci = cached
        elif cached == incoming and text is not None:
            ct, ci = text, image
        else:
            return None, "Cached tokens lack a modality split."
    if cached and model.startswith("gpt-image-2.5-"):
        return None, "Direct Images API 2.5 has no documented cached rate."
    if text is None:
        check(not cached)
        return None, UNSPLIT_EDIT
    check(ct <= text and ci <= image)
    return {
        "text_input": text - ct,
        "image_input": image - ci,
        "cached_text": ct,
        "cached_image": ci,
        "image_output": outgoing,
    }, None


def estimate(snapshot, model, usage, *, edit):
    info, rates = snapshot
    result = {"currency": "USD", "pricing": info}
    if not isinstance(model, str) or model not in rates:
        return {**result, "status": "unavailable", "reason": "Unrecognized reported model."}
    result["model"] = model
    if not isinstance(usage, dict) or not usage:
        return {**result, "status": "unavailable", "reason": "Usage missing."}
    try:
        counts, reason = breakdown(usage, model, edit)
    except (KeyError, ValueError, TypeError):
        return {
            **result,
            "status": "unavailable",
            "reason": "Incomplete, inconsistent or unsupported usage.",
        }
    unit = {k: Decimal(v) / 1_000_000 for k, v in rates[model].items()}
    if counts is None:
        if reason != UNSPLIT_EDIT:
            return {**result, "status": "unavailable", "reason": reason}
        low, high = sorted([unit["text_input"], unit["image_input"]])
        output = unit["image_output"] * usage["output_tokens"]
        return {
            **result,
            "status": "range",
            "reason": reason,
            "min_usd": usd(output + low * usage["input_tokens"]),
            "max_usd": usd(output + high * usage["input_tokens"]),
        }
    charges = {k: unit[k] * n for k, n in counts.items()}
    return {
        **result,
        "status": "estimated",
        "total_usd": usd(sum(charges.values())),
        "items": {
            k: {"tokens": counts[k], "usd": usd(charge)} for k, charge in charges.items() if counts[k]
        },
    }


def batch_total(costs, planned):
    """Aggregate one usage record per HTTP response, even when n > 1."""
    priced = [c for c in costs if c["status"] != "unavailable"]
    result = {
        "currency": "USD",
        "requests_planned": planned,
        "responses": len(costs),
        "requests_priced": len(priced),
    }
    if not priced:
        return {**result, "status": "unavailable"}
    low, high = (
        sum(Decimal(c.get("total_usd") or c[k]) for c in priced) for k in ("min_usd", "max_usd")
    )
    if len(priced) != planned:
        return {
            **result,
            "status": "partial",
            "subtotal_min_usd": usd(low),
            "subtotal_max_usd": usd(high),
        }
    if low == high:
        return {**result, "status": "estimated", "total_usd": usd(low)}
    return {**result, "status": "range", "min_usd": usd(low), "max_usd": usd(high)}
