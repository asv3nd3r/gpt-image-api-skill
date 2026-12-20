"""Offline tests for the price source, cache, usage math and replay CLI."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from test_image import api, cli, image

p = cli.pricing
MODEL = "gpt-image-2.6-sunburst"
GEN = {"input_tokens": 147, "output_tokens": 2511, "total_tokens": 2658}
EDIT = {"input_tokens": 1592, "output_tokens": 812, "total_tokens": 2404}
DOC = (
    """Prices per 1M tokens unless noted.

<a id="image-generation"></a>
Images
Speed
Standard
### Grouped Pricing Table data
| Model | Modality | Input | Output | Cached input |
| --- | --- | --- | --- | --- |
"""
    + "".join(
        f"| {model} | Image | $8.00 | $31.00 | $2.00 |\n| {model} | Text | $5.00 | - | $1.25 |\n"
        for model in sorted(p.MODELS)
    )
    + f"| other | Image | $1 | $2 | $3 |\n\nBatch\n| {MODEL} | Image | $4 | $15 | $1 |\n"
)


class Rates(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.cache = self.root / "cache" / "pricing.json"
        stack.enter_context(patch.object(p, "CACHE", self.cache))
        stack.enter_context(patch.object(cli, "PERSONAL", self.root / "config.toml"))
        self.http = stack.enter_context(patch.object(p.http.client, "HTTPSConnection"))
        self.conn = self.http.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = "text/markdown; charset=utf-8"
        self.response.read.return_value = DOC.encode()
        self.stdout = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(patch.dict(os.environ, {}, clear=False))
        os.environ.pop("OPENAI_API_KEY", None)

    def test_price_and_image_requests_are_separate(self):
        os.environ.update(OPENAI_API_KEY="private-sample", OPENAI_BASE_URL="")
        images = MagicMock()
        reply = images.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(api(image(), usage=GEN)).encode()
        self.http.side_effect = [self.conn, images, images]
        for name in ("first", "second"):
            cli.run(["generate", "--prompt", "private-prompt", "--out", str(self.root / name)])
        hosts = [call.args[0] for call in self.http.call_args_list]
        self.assertEqual(hosts, ["developers.openai.com", "api.openai.com", "api.openai.com"])
        self.conn.request.assert_called_once_with(
            "GET", "/api/docs/pricing.md", headers={"Accept": "text/markdown"}
        )
        self.assertNotIn("private", self.cache.read_text())
        self.assertNotIn("private", self.stdout.getvalue())
        self.assertEqual(images.request.call_count, 2)
        reports = [
            json.loads(line)["estimated_cost"]
            for line in self.stdout.getvalue().splitlines()
            if "estimated_cost" in line
        ]
        self.assertEqual([r["pricing"]["source"] for r in reports], ["live", "cache"])
        self.assertEqual([r["total_usd"] for r in reports], ["0.078576"] * 2)

    def test_refresh_failure_does_not_cancel_generation(self):
        os.environ.update(OPENAI_API_KEY="private-sample", OPENAI_BASE_URL="")
        self.response.status = 503
        with patch.object(cli, "post", return_value=api(image(), usage=GEN)) as post:
            cli.run(["generate", "--prompt", "test", "--out", str(self.root / "still")])
        post.assert_called_once()
        cost = json.loads(self.stdout.getvalue().splitlines()[-1])["estimated_cost"]
        self.assertEqual(cost["total_usd"], "0.076065")
        self.assertTrue(cost["pricing"]["stale"])
        self.assertTrue((self.root / "still.png").is_file())

    def test_only_standard_and_no_auth(self):
        os.environ["OPENAI_API_KEY"] = "private-sample"
        rates = p.fetch()
        self.assertEqual(rates.keys(), p.MODELS)
        self.assertEqual(rates[MODEL]["image_output"], "31.00")
        self.assertEqual(self.http.call_args.args, ("developers.openai.com",))
        self.assertTrue(self.http.call_args.kwargs["context"].check_hostname)
        self.assertLessEqual(self.http.call_args.kwargs["timeout"], 5)
        self.conn.request.assert_called_once_with(
            "GET", "/api/docs/pricing.md", headers={"Accept": "text/markdown"}
        )
        self.response.read.assert_called_once_with(p.LIMIT + 1)
        self.conn.close.assert_called_once()

    def test_reject_bad_documents(self):
        for old, new in (
            ("1M", "1K"),
            ("Standard", "Batch"),
            ("Input | Output", "Output | Input"),
            ("Image | $8.00", "Text | $8.00"),
            (MODEL, "absent"),
            ("$5.00", "$1.00"),
            ("$8.00", "$-8.00"),
            ("$8.00", "$0.00"),
            ("$31.00", "$1e3"),
            ("$31.00", "$1001"),
            ("$31.00", "$NaN"),
            ("$31.00", "€31.00"),
            ("$31.00", "$31.00 per 1K"),
            ("$31.00", "$31.00 | surprise"),
            ("$31.00", "$31.0000001"),
            ("$1.25", "-"),
            ("$1.25 |", f"$1.25 |\n| {MODEL} | Image | $8 | $30 | $2 |"),
        ):
            with self.subTest(change=new), self.assertRaises(ValueError):
                p.parse_markdown(DOC.replace(old, new, 1))

    def test_reject_redirect_html_and_oversize(self):
        for status, mime, content in (
            (302, "text/markdown", DOC.encode()),
            (200, "text/html", DOC.encode()),
            (200, "text/plain", b"\xff"),
            (200, "text/markdown", DOC.encode() + b" " * p.LIMIT),
        ):
            self.response.status = status
            self.response.getheader.return_value = mime
            self.response.read.return_value = content
            with self.assertRaises(ValueError):
                p.fetch()
        self.assertEqual(self.conn.request.call_count, 4)
        self.assertEqual(self.conn.close.call_count, 4)

    def test_first_use_expiry_and_manual_refresh(self):
        with patch.object(p.time, "time", return_value=1800000000) as clock:
            info, rates = p.prices()
            self.assertEqual(info["source"], "live")
            self.assertFalse(info["stale"])
            self.assertEqual(p.estimate((info, rates), MODEL, GEN, edit=False)["total_usd"], "0.078576")
            clock.return_value += 7 * 86400 - 1
            self.assertEqual(p.prices()[0]["source"], "cache")
            self.assertEqual(self.http.call_count, 1)
            clock.return_value += 1
            self.assertTrue(p.prices(offline=True)[0]["stale"])
            self.assertEqual(p.prices()[0]["source"], "live")
            self.assertEqual(p.prices(force=True)[0]["source"], "live")
            self.assertEqual(self.http.call_count, 3)
            self.assertEqual(list(self.cache.parent.iterdir()), [self.cache])

    def test_failure_cooldown_then_recovery(self):
        self.conn.request.side_effect = TimeoutError("sensitive")
        info, rates = p.prices()
        self.assertEqual(rates, p.FALLBACK)
        self.assertEqual(info["source"], "bundled")
        self.assertTrue(info["stale"])
        self.assertNotIn("sensitive", str(info))
        self.assertFalse(self.cache.exists())
        self.conn.request.side_effect = None
        self.assertIn("deferred", p.prices()[0]["warning"])
        self.assertEqual(self.http.call_count, 1)
        retry = self.cache.with_suffix(".retry")
        stamp = int(retry.stat().st_mtime)
        with patch.object(p.time, "time", return_value=stamp + 6 * 3600):
            self.assertEqual(p.prices()[0]["source"], "live")
        self.assertFalse(retry.exists())

    def test_broken_format_preserves_last_good_cache(self):
        p.prices()
        good = self.cache.read_bytes()
        self.response.read.return_value = b"unexpected content"
        now = json.loads(good)["checked"] + p.TTL
        with patch.object(p.time, "time", return_value=now):
            info, rates = p.prices()
            self.assertEqual(info["source"], "cache")
            self.assertTrue(info["stale"])
            self.assertIn("warning", info)
            self.assertEqual(rates[MODEL]["image_output"], "31.00")
            self.assertEqual(self.cache.read_bytes(), good)
            self.response.read.return_value = DOC.encode()
            self.assertEqual(p.prices(force=True)[0]["source"], "live")

    def test_invalid_cache_is_ignored(self):
        p.prices()
        good = self.cache.read_bytes()
        for bad in (
            b"{",
            b"A" * 16385,
            b"[]",
            b'{"schema":1,' + good[1:],
            good.replace(b"31.00", b"1.2e3"),
            good.replace(b"developers", b"untrusted"),
            good.replace(b'"schema": 1', b'"schema": true'),
            json.dumps({**json.loads(good), "checked": 10**20}).encode(),
        ):
            self.cache.write_bytes(bad)
            self.assertEqual(p.prices(offline=True)[0]["source"], "bundled")
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(p.prices()[0]["source"], "live")

    def test_atomic_replace_failure(self):
        p.prices()
        original = self.cache.read_bytes()
        self.response.read.return_value = DOC.replace("31.00", "32.00").encode()
        with patch.object(p.os, "replace", side_effect=PermissionError()):
            info, rates = p.prices(force=True)
        self.assertEqual(info["source"], "live")
        self.assertIn("warning", info)
        self.assertEqual(rates[MODEL]["image_output"], "32.00")
        self.assertEqual(self.cache.read_bytes(), original)
        self.assertEqual(list(self.cache.parent.iterdir()), [self.cache])

    def test_unwritable_cache_and_no_internet(self):
        self.cache.parent.write_text("not a folder")
        self.http.side_effect = OSError("secret")
        info, _ = p.prices()
        self.assertEqual(info["source"], "bundled")
        self.assertNotIn("secret", str(info))
        self.assertIn("not saved", info["warning"])

    def test_manual_failure_is_visible(self):
        self.response.status = 503
        with self.assertRaisesRegex(cli.Problem, "Refresh failed"):
            cli.run(["pricing", "--refresh"])
        display = json.loads(self.stdout.getvalue())
        self.assertEqual(display["pricing"]["source"], "bundled")
        self.assertEqual(display["ttl_days"], 7)

    def test_offline_cli(self):
        cli.run(["pricing", "--offline"])
        self.assertFalse(self.cache.parent.exists())
        display = json.loads(self.stdout.getvalue())
        self.assertEqual(display["url"], p.SOURCE)
        self.assertEqual(display["usd_per_million"], p.FALLBACK)
        self.http.assert_not_called()

    def test_usage_cli_replay_redacts_prompt(self):
        path = self.root / "saved.json"
        flags = ["cost", "--usage", str(path), "--model", MODEL, "--operation", "generate"]
        for record in (GEN, {"usage": GEN}, {"request_usage": GEN, "prompt": "sensitive"}):
            path.write_text(json.dumps(record), encoding="utf-8-sig")
            cli.run(flags)
        for row in self.stdout.getvalue().splitlines():
            self.assertEqual(json.loads(row)["estimated_cost"]["total_usd"], "0.076065")
        self.assertNotIn("sensitive", self.stdout.getvalue())
        self.http.assert_not_called()
        self.assertFalse(self.cache.parent.exists())

    def test_reject_ambiguous_usage_files(self):
        path = self.root / "saved.json"
        flags = ["cost", "--usage", str(path), "--model", MODEL, "--operation", "generate"]
        for raw in (
            '{"usage":{},"usage":{}}',
            '{"request_usage":{},"usage":{"input_tokens":1,"output_tokens":2}}',
            '{"estimated_cost":{"status":"range"},"request_usage":{"input_tokens":1,"output_tokens":2}}',
            '{"estimated_cost":{"status":"estimated","model":"other"},"request_usage":{"input_tokens":1,"output_tokens":2}}',
            '{"estimated_cost":[],"request_usage":{"input_tokens":1,"output_tokens":2}}',
            '{"request":{"endpoint":"/v1/images/edits"},"request_usage":{"input_tokens":1,"output_tokens":1}}',
            '{"model":"other","usage":{"input_tokens":1,"output_tokens":2}}',
            '{"usage":null}',
            "[]",
            " " * (512 * 1024 + 1),
        ):
            path.write_text(raw)
            with self.assertRaises(cli.Problem):
                cli.run(flags)
        self.http.assert_not_called()

    def test_saved_unavailable_usage_stays_unavailable(self):
        os.environ.update(OPENAI_API_KEY="private-sample", OPENAI_BASE_URL="")
        for n, values in enumerate(
            (
                {"model": "unexpected", "usage": GEN},
                {"model": [], "usage": GEN},
                {"usage": {**GEN, "total_tokens": -1}},
                {"usage": {**GEN, "input_tokens_details": {"image_tokens": "invalid"}}},
            )
        ):
            destination = self.root / f"example-{n}.png"
            with patch.object(cli, "post", return_value=api(image(), **values)):
                cli.run(
                    [
                        "generate",
                        "--prompt",
                        "private-prompt",
                        "--out",
                        str(destination),
                        "--save-prompt",
                        "--offline-pricing",
                    ]
                )
            path = destination.with_suffix(".png.json")
            saved = json.loads(path.read_bytes())
            self.assertEqual(saved["estimated_cost"]["status"], "unavailable")
            with self.assertRaisesRegex(cli.Problem, "Cannot price"):
                cli.run(["cost", "--usage", str(path), "--model", MODEL, "--operation", "generate"])
            replay = json.loads(self.stdout.getvalue().splitlines()[-1])["estimated_cost"]
            self.assertEqual(replay["status"], "unavailable")
            self.assertNotIn("total_usd", replay)
            summary = {key: saved[key] for key in ("reported", "request_usage", "estimated_cost")}
            log = self.root / "summary.json"
            log.write_text(json.dumps(summary))
            with self.assertRaisesRegex(cli.Problem, "Cannot price"):
                cli.run(["cost", "--usage", str(log), "--model", MODEL, "--operation", "generate"])
            self.assertEqual(
                json.loads(self.stdout.getvalue().splitlines()[-1])["estimated_cost"], replay
            )
        self.http.assert_not_called()

    def test_saved_cost_is_recomputed_using_current_local_prices(self):
        path = self.root / "valid.json"
        path.write_text(
            json.dumps(
                {
                    "request_usage": GEN,
                    "estimated_cost": {"model": MODEL, "status": "estimated", "total_usd": "0.076065"},
                }
            )
        )
        p.prices(force=True)
        cli.run(["cost", "--usage", str(path), "--model", MODEL, "--operation", "generate"])
        cost = json.loads(self.stdout.getvalue())["estimated_cost"]
        self.assertEqual(cost["total_usd"], "0.078576")
        self.assertEqual(cost["pricing"]["source"], "cache")
        self.http.assert_called_once()


class Estimates(unittest.TestCase):
    @staticmethod
    def estimate(usage, edit=True, model=MODEL):
        return p.estimate(({"source": "bundled"}, p.FALLBACK), model, usage, edit=edit)

    def test_generation(self):
        for model in p.MODELS:
            result = self.estimate(GEN, False, model)
            self.assertEqual(result["total_usd"], "0.076065")
            self.assertEqual(result["currency"], "USD")
            self.assertEqual(result["items"]["text_input"], {"tokens": 147, "usd": "0.000735"})
            self.assertEqual(result["items"]["image_output"]["usd"], "0.075330")

    def test_edit_without_split(self):
        result = self.estimate(EDIT)
        self.assertEqual(result["status"], "range")
        self.assertEqual((result["min_usd"], result["max_usd"]), ("0.032320", "0.037096"))
        self.assertNotIn("total_usd", result)

    def test_edit_breakdown(self):
        for detail in (
            {"image_tokens": 1500, "text_tokens": 92},
            {"text_tokens": 92},
            {"image_tokens": 1500},
        ):
            usage = {
                **EDIT,
                "input_tokens_details": detail,
                "output_tokens_details": {"image_tokens": 812, "text_tokens": 0},
            }
            result = self.estimate(usage)
            self.assertEqual(result["total_usd"], "0.036820")
            self.assertEqual(result["items"]["image_input"]["usd"], "0.012000")

    def test_cached_exact_amounts_without_double_billing(self):
        details = {
            "text_tokens": 92,
            "image_tokens": 1500,
            "cached_tokens": 501,
            "cached_tokens_details": {"text_tokens": 1, "image_tokens": 500},
        }
        usage = {**EDIT, "input_tokens_details": details}
        result = self.estimate(usage)
        self.assertEqual(result["total_usd"], "0.03381625")
        self.assertEqual(result["items"]["cached_text"]["usd"], "0.00000125")
        self.assertEqual(result["items"]["image_input"]["tokens"], 1000)
        self.assertEqual(sum(item["tokens"] for item in result["items"].values()), 2404)
        self.assertEqual(self.estimate(usage, model="gpt-image-2.5-flare")["status"], "unavailable")
        del details["cached_tokens_details"]
        self.assertEqual(self.estimate(usage)["status"], "unavailable")
        details["cached_tokens"] = 1592
        self.assertEqual(self.estimate(usage)["total_usd"], "0.027475")
        self.assertEqual(
            self.estimate({**GEN, "input_tokens_details": {"cached_tokens": 1}}, False)["total_usd"],
            "0.07606125",
        )

    def test_unavailable(self):
        for usage in (
            None,
            [],
            {},
            {"input_tokens": 1},
            {**GEN, "input_tokens": True},
            {**GEN, "total_tokens": 0},
            {"input_tokens": 0, "output_tokens": 0},
            {"input_tokens": -1, "output_tokens": 1},
            {"input_tokens": 1.5, "output_tokens": 10},
            {**EDIT, "output_tokens_details": {"text_tokens": 3}},
            {**EDIT, "output_tokens_details": {"image_tokens": 813}},
            {**EDIT, "input_tokens_details": []},
            *(
                {**EDIT, "input_tokens_details": d}
                for d in (
                    {"text_tokens": -1},
                    {"image_tokens": 2000},
                    {"image_tokens": 0, "text_tokens": 0},
                    {"cached_tokens": 1593},
                    {"cached_tokens": "0"},
                    {"cached_tokens_details": {}},
                    {
                        "cached_tokens": 2,
                        "cached_tokens_details": {"image_tokens": 1, "text_tokens": 2},
                    },
                    {"text_tokens": 1, "cached_tokens_details": {"image_tokens": 0, "text_tokens": 2}},
                )
            ),
        ):
            with self.subTest(usage=usage):
                result = self.estimate(usage)
                self.assertEqual(result["status"], "unavailable")
                self.assertNotIn("total_usd", result)
        self.assertEqual(self.estimate(GEN, False, "other")["status"], "unavailable")

    def test_batch_summary(self):
        gen = self.estimate(GEN, False)
        edit = self.estimate(EDIT)
        missing = self.estimate(None)
        total = p.batch_total([gen, edit], 2)
        self.assertEqual(total["status"], "range")
        self.assertEqual((total["min_usd"], total["max_usd"]), ("0.108385", "0.113161"))
        self.assertEqual(p.batch_total([gen, gen], 2)["total_usd"], "0.152130")
        self.assertEqual(p.batch_total([missing], 1)["status"], "unavailable")
        for costs in ([gen, missing], [gen]):
            summary = p.batch_total(costs, 2)
            self.assertEqual(summary["status"], "partial")
            self.assertEqual(summary["requests_priced"], 1)
            self.assertNotIn("total_usd", summary)
            self.assertEqual(summary["subtotal_min_usd"], "0.076065")

    def test_usage_redaction(self):
        details = {
            "text_tokens": 12,
            "raw": "sensitive",
            "cached_tokens_details": {"text_tokens": 1, "api": "private"},
        }
        safe = p.usage_fields({**GEN, "input_tokens_details": details, "secret": "private"})
        self.assertEqual(
            safe["input_tokens_details"],
            {"text_tokens": 12, "cached_tokens_details": {"text_tokens": 1}},
        )
        self.assertNotIn("secret", safe)
