"""Offline behavior tests. No project secrets, network calls or paid requests."""

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents" / "skills" / "gpt-image-api"
CLI = SKILL / "scripts" / "image_gen.py"
spec = importlib.util.spec_from_file_location("gpt_image", CLI)
cli = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cli
spec.loader.exec_module(cli)


def image(fmt="PNG", size=(48, 32), alpha=255):
    buf = io.BytesIO()
    rgb = Image.new("RGBA", size, (1, 20, 70, alpha))
    (rgb.convert("RGB") if fmt == "JPEG" else rgb).save(buf, format=fmt)
    return buf.getvalue()


def api(raw, **values):
    return {"data": [{"b64_json": base64.b64encode(raw).decode()}], **values}


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="image tests ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out" / "hero"
        self.path = self.out.with_suffix(".png")
        self.pref = self.root / "settings.toml"
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(cli, "PERSONAL", self.pref))
        self.stack.enter_context(patch.object(cli.pricing, "CACHE", self.root / "pricing.json"))
        self.stack.enter_context(
            patch.object(cli.pricing, "prices", return_value=cli.pricing.prices(offline=True))
        )
        self.stack.enter_context(
            patch.dict(os.environ, {"OPENAI_API_KEY": "test-local", "OPENAI_BASE_URL": ""})
        )
        self.stream = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.http = self.stack.enter_context(patch.object(cli.http.client, "HTTPSConnection"))
        self.http.side_effect = AssertionError("Unexpected connection")
        self.gen = ["generate", "--prompt", "private-sample", "--out", str(self.out)]
        self.source = self.root / "source.png"
        self.edit = ["edit", "--prompt", "red", "--image", str(self.source), "--out", str(self.out)]
        self.jobs = self.root / "jobs.jsonl"
        self.batch = ["generate-batch", "--input", str(self.jobs), "--out-dir", str(self.out)]

    def execute(self, argv, response=None):
        with patch.object(cli, "post", return_value=response) as send:
            cli.run(argv)
        return send

    def reject(self, argv):
        with patch.object(cli, "post") as send:
            with self.assertRaises(cli.Problem):
                cli.run(argv)
            send.assert_not_called()

    def rows(self):
        return [json.loads(s) for s in self.stream.getvalue().splitlines()]

    def test_offline_default(self):
        os.environ.pop("OPENAI_API_KEY")
        self.execute(self.gen + ["--dry-run"]).assert_not_called()
        cli.pricing.prices.assert_not_called()
        (row,) = self.rows()
        self.assertEqual(
            (row["preset"], row["size"], row["quality"], row["n"]), ("pro", "2048x2048", "xhigh", 1)
        )
        self.assertEqual(row["model"], "gpt-image-2.6-sunburst")
        self.assertFalse(self.out.parent.exists())
        self.assertNotIn("private-sample", self.stream.getvalue())

    def test_modes(self):
        for preset, quality, landscape in [
            ("draft", "medium", "1280x720"),
            ("standard", "high", "2048x1152"),
            ("pro", "xhigh", "2048x1152"),
            ("ultra", "max", "3840x2160"),
        ]:
            self.execute(self.gen + ["--preset", preset, "--ratio", "16:9", "--dry-run"])
            row = self.rows()[-1]
            self.assertEqual((row["quality"], row["size"]), (quality, landscape))
        self.assertEqual(cli.dimensions("4K", "9:16"), "2160x3840")
        self.assertEqual(cli.dimensions("4K", "1:1"), "2880x2880")

    def test_unusual_ratio_keeps_draft_small(self):
        self.assertEqual(cli.dimensions("1K", "177:100"), "1088x608")
        self.assertEqual(cli.dimensions("1K", "100:177"), "608x1088")

    def test_invalid_destination(self):
        for name in (
            "lake?evening",
            "lake|evening",
            "lake:evening",
            "lake*evening",
            "NUL",
            "con.txt.png",
            "com1",
            "bad./name",
            "a" * 256,
        ):
            self.reject(["generate", "--prompt", "x", "--out", str(self.root / name)])
        self.path.parent.mkdir()
        self.path.with_suffix(".png.json").write_bytes(b"saved")
        self.reject(self.gen + ["--save-prompt"])

    def test_batch_geometry_overrides(self):
        self.jobs.write_text('{"prompt":"a","size":"1024x1024"}\n{"prompt":"b"}')
        self.execute(self.batch + ["--ratio", "16:9", "--dry-run"])
        self.assertEqual([row["size"] for row in self.rows()], ["1024x1024", "2048x1152"])
        self.jobs.write_text('{"prompt":"a","ratio":"9:16"}')
        self.execute(self.batch + ["--size", "auto", "--dry-run"])
        self.assertEqual(self.rows()[-1]["size"], "1152x2048")

    def test_grid(self):
        for resolution in cli.EDGES:
            for a in range(1, 65):
                for b in range(a, a * 3 + 1):
                    w, h = map(int, cli.dimensions(resolution, f"{a}:{b}").split("x"))
                    self.assertEqual((w % 16, h % 16), (0, 0))
                    self.assertTrue(655360 <= w * h <= 8294400)
                    self.assertTrue(w <= h <= min(3 * w, 3840))
                    self.assertLess(abs((w / h) / (a / b) - 1), 0.025)

    def test_bad_options_before_payment(self):
        for pair in [
            ("--ratio", "4:1"),
            ("--size", "640x640"),
            ("--size", "4000x2000"),
            ("--n", "11"),
            ("--size", "3840x3840"),
            ("--size", "997x1024"),
            ("--ratio", "0:9"),
            ("--size", "3072x768"),
            ("--compression", "0"),
        ]:
            self.reject(self.gen + list(pair))
        self.reject(self.gen + ["--ratio", "1:1", "--size", "auto"])
        self.reject(self.gen + ["--format", "jpeg", "--background", "transparent"])
        self.reject(self.gen + ["--model", "gpt-image-2.5-flare", "--complexity", "low"])
        self.reject(["generate", "--prompt", "  "])

    def test_personal_preferences_and_priority(self):
        self.pref.write_text(
            'preset="draft"\nratio="4:5"\nformat="webp"\n'
            '[presets.draft]\nquality="high"\nresolution="2K"\n'
        )
        self.execute(self.gen + ["--dry-run"])
        self.execute(self.gen + ["--dry-run", "--quality", "low", "--size", "auto"])
        a, b = self.rows()
        self.assertEqual(
            (a["preset"], a["quality"], a["size"], a["output_format"]),
            ("draft", "high", "1664x2080", "webp"),
        )
        self.assertEqual((b["quality"], b["size"]), ("low", "auto"))

    def test_explicit_config(self):
        self.pref.write_text('model="bogus"')
        self.reject(self.gen)
        other = self.root / "other.toml"
        other.write_text('model="gpt-image-2.6-flare"')
        self.execute(["presets", "--config", str(other)])
        self.assertEqual(json.loads(self.stream.getvalue())["model"], "gpt-image-2.6-flare")

    def test_unknown_settings(self):
        for text in [
            'api_key="private"',
            'base_url="http://example.org"',
            "preset=3",
            "[presets.pro]\nn=4",
            'ratio="100:1"',
            "[presets]\npro=false",
        ]:
            self.pref.write_text(text)
            self.reject(self.gen)
        self.assertNotIn("private", self.stream.getvalue())

    def test_auth_env_default_and_bad_config(self):
        with patch.object(cli.subprocess, "run") as lookup:
            self.execute(["auth", "check"]).assert_not_called()
            self.assertEqual(self.rows(), [{"source": "env", "readable": True}])
            for value in ("", "one two", "a\nb"):
                os.environ["OPENAI_API_KEY"] = value
                self.reject(["auth", "check"])
            self.pref.write_text('auth_source = "other"')
            self.reject(["auth", "check"])
            lookup.assert_not_called()
        cli.pricing.prices.assert_not_called()

    def test_keychain_check_and_live(self):
        self.pref.write_text('auth_source = "keychain"')
        with patch.object(cli.sys, "platform", "darwin"), patch.object(cli.subprocess, "run") as lookup:
            lookup.return_value = cli.subprocess.CompletedProcess([], 0, b"synthetic-secret\n")
            self.execute(self.gen + ["--dry-run"])
            self.execute(["presets"])
            lookup.assert_not_called()
            self.execute(["auth", "check", "--config", str(self.pref)]).assert_not_called()
            self.assertEqual(json.loads(self.stream.getvalue().splitlines()[-1]), {"source": "keychain", "readable": True})
            cli.pricing.prices.assert_not_called()
            lookup.assert_called_once()
            command = lookup.call_args.args[0]
            self.assertEqual(command[:-1], [
                "/usr/bin/security", "find-generic-password", "-s", "gpt-image-api",
                "-a", "OPENAI_API_KEY", "-w",
            ])
            self.assertEqual(Path(command[-1]), Path.home() / "Library/Keychains/login.keychain-db")
            self.assertEqual(lookup.call_args.kwargs["env"], {})
            lookup.reset_mock()
            send = self.execute(self.gen, api(image()))
            lookup.assert_called_once()
            self.assertEqual(send.call_args.args[1], "synthetic-secret")
            self.assertNotIn("auth_source", send.call_args.args[0].payload)
            self.assertNotIn("synthetic-secret", self.stream.getvalue())
            self.assertEqual(os.environ["OPENAI_API_KEY"], "test-local")

    def test_keychain_failures_do_not_use_environment(self):
        self.pref.write_text('auth_source = "keychain"')
        with patch.object(cli.subprocess, "run") as lookup:
            with patch.object(cli.sys, "platform", "linux"):
                self.reject(["auth", "check"])
                lookup.assert_not_called()
            with patch.object(cli.sys, "platform", "darwin"):
                for status, data in [(44, b""), (1, b"private"), (0, b""), (0, b"bad key"), (0, b"\xff")]:
                    lookup.return_value = cli.subprocess.CompletedProcess([], status, data)
                    self.reject(self.gen)
                for error in (OSError("private"), cli.subprocess.TimeoutExpired("private", 120)):
                    lookup.side_effect = error
                    with self.assertRaises(cli.Problem) as caught:
                        cli.run(["auth", "check"])
                    self.assertNotIn("private", str(caught.exception))
        cli.pricing.prices.assert_not_called()
        self.assertFalse(self.out.parent.exists())
        self.assertNotIn("private", self.stream.getvalue())

    def test_missing_key(self):
        os.environ.pop("OPENAI_API_KEY")
        self.reject(self.gen)
        cli.pricing.prices.assert_not_called()
        self.assertFalse(self.out.parent.exists())

    def test_custom_endpoint(self):
        os.environ["OPENAI_BASE_URL"] = "https://example.org"
        self.reject(self.gen)

    def test_actual_bytes_and_privacy(self):
        raw = image()
        result = api(
            raw,
            quality="medium",
            usage={"input_tokens": 2, "output_tokens": 3, "private": "private-sample"},
        )
        self.execute(self.gen, result)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        _plan, record, report = self.rows()
        self.assertEqual(record["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(record["size"], "48x32")
        self.assertEqual(set(record["differs"]), {"size", "quality"})
        self.assertEqual(report["request_usage"], {"input_tokens": 2, "output_tokens": 3})
        self.assertNotIn("private-sample", self.stream.getvalue())
        self.assertNotIn("test-local", self.stream.getvalue())

    def test_prompt_opt_in(self):
        prompt = self.root / "prompt.txt"
        prompt.write_text("Синяя чашка", encoding="utf-8-sig")
        self.execute(
            ["generate", "--prompt-file", str(prompt), "--out", str(self.out), "--save-prompt"],
            api(image()),
        )
        meta = json.loads(self.path.with_suffix(".png.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["prompt"], "Синяя чашка")
        self.assertNotIn("test-local", str(meta))
        self.assertEqual(meta["estimated_cost"]["status"], "unavailable")

    def test_edit_cost_in_result_and_metadata(self):
        self.source.write_bytes(image())
        usage = {
            "input_tokens": 300,
            "input_tokens_details": {"text_tokens": 100, "image_tokens": 200, "private": "hidden"},
            "output_tokens": 1000,
        }
        self.execute(self.edit + ["--save-prompt", "--offline-pricing"], api(image(), usage=usage))
        cli.pricing.prices.assert_called_once_with(offline=True)
        summary = self.rows()[-1]
        meta = json.loads(self.path.with_suffix(".png.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["estimated_cost"], summary["estimated_cost"])
        self.assertEqual(meta["estimated_cost"]["total_usd"], "0.032100")
        self.assertEqual(meta["request_usage"]["input_tokens_details"]["image_tokens"], 200)
        self.assertNotIn("hidden", str(meta))
        self.assertNotIn("hidden", self.stream.getvalue())

    def test_edit_cost_bounds(self):
        self.source.write_bytes(image())
        self.execute(self.edit, api(image(), usage={"input_tokens": 1592, "output_tokens": 812}))
        summary = self.rows()[-1]["estimated_cost"]
        self.assertEqual(summary["status"], "range")
        self.assertEqual(summary["max_usd"], "0.037096")

    def test_cost_unknown_model_and_malformed_usage_preserve_files(self):
        for name, fields in (
            ("unknown", {"model": "unexpected", "usage": {"input_tokens": 1, "output_tokens": 10}}),
            ("malformed", {"usage": {"input_tokens": 1, "output_tokens": "secret"}}),
            ("missing", {}),
        ):
            dest = self.root / (name + ".png")
            self.execute(self.gen[:-1] + [str(dest)], api(image(), **fields))
            self.assertTrue(dest.exists())
            cost = self.rows()[-1]["estimated_cost"]
            self.assertEqual(cost["status"], "unavailable")
            self.assertNotIn("secret", self.stream.getvalue())
            self.assertNotIn("unexpected", self.stream.getvalue())

    def test_usage_reported_on_failed_save(self):
        with (
            patch.object(cli, "_write_file", side_effect=PermissionError()),
            self.assertRaises(PermissionError),
        ):
            self.execute(self.gen, api(image(), usage={"input_tokens": 100, "output_tokens": 200}))
        self.assertEqual(self.rows()[-1]["estimated_cost"]["total_usd"], "0.006500")

    def test_edit_snapshot(self):
        raw = image()
        self.source.write_bytes(raw)
        mask = self.root / "mask.png"
        mask.write_bytes(image(alpha=0))
        self.pref.write_text('ratio="1:1"')
        send = self.execute(self.edit + ["--mask", str(mask)], api(image(alpha=0)))
        job = send.call_args.args[0]
        self.assertEqual(job.endpoint, "/v1/images/edits")
        self.assertFalse(job.payload["store"])
        self.assertEqual(job.payload["size"], "2064x1376")
        self.assertTrue(job.payload["mask"]["image_url"].startswith("data:image/png;base64,"))
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertNotIn("base64", self.stream.getvalue())
        self.assertTrue(self.rows()[1]["transparent"])

    def test_bad_masks(self):
        self.source.write_bytes(image())
        for raw in (image(), image("JPEG"), image(size=(49, 32), alpha=0), b"broken"):
            mask = self.root / "mask.png"
            mask.write_bytes(raw)
            self.reject(self.edit + ["--mask", str(mask)])

    def test_reference_order_and_markup(self):
        self.source.write_bytes(image())
        reference = self.root / "view.jpg"
        reference.write_bytes(image("JPEG"))
        mark = self.root / "draw.png"
        mark.write_bytes(image(alpha=0))
        send = self.execute(
            self.edit + ["--image", str(reference), "--markup", str(mark)], api(image())
        )
        job = send.call_args.args[0]
        self.assertEqual(len(job.payload["images"]), 2)
        self.assertIn("image/jpeg", job.payload["images"][1]["image_url"])
        self.assertIn("markup", job.payload)

    def test_collision(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"original")
        self.reject(self.gen)
        self.assertEqual(self.path.read_bytes(), b"original")
        target = cli._write_file(b"new", self.path)
        self.assertEqual(target.name, "hero-2.png")
        self.assertEqual(self.path.read_bytes(), b"original")

    def test_changed_format(self):
        self.execute(self.gen + ["--background", "transparent"], api(image("JPEG")))
        self.assertEqual(self.path.with_suffix(".jpeg").read_bytes(), image("JPEG"))
        self.assertIn("missing transparency", self.rows()[1]["differs"])

    def test_no_url_fetch(self):
        for item in (
            {"url": "https://example.org/image"},
            {"b64_json": "!!!!"},
            {"b64_json": "Zm9v"},
            {"b64_json": ""},
        ):
            with self.assertRaises(cli.Problem):
                self.execute(self.gen, {"data": [item]})
        self.assertFalse(self.path.exists())

    def test_bad_batch_preflight(self):
        for line in [
            '{"prompt":"b","n":true}',
            '{"prompt":"b","out":"../escape"}',
            '{"prompt":"b","out":"C:alternate"}',
            '{"prompt":"b","out":"a.PNG"}',
            '{"prompt":"b","image":"source.png"}',
            '{"prompt":"b","n":10}',
            '{"prompt":"b","n":2,"n":3}',
            '{"prompt":"b","quality":[]}',
            "null",
        ]:
            self.jobs.write_text('{"prompt":"a","out":"a"}\n' + line)
            self.reject(self.batch)
        self.assertFalse(self.out.exists())

    def test_batch_success(self):
        self.jobs.write_text('{"prompt":"a","out":"a","quality":"low"}\n{"prompt":"b"}')
        send = self.execute(self.batch + ["--quality", "max"], api(image()))
        self.assertEqual(
            [call.args[0].payload["quality"] for call in send.call_args_list], ["low", "max"]
        )
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.png", "image-02.png"])
        self.assertEqual(self.rows()[-1]["batch_cost"]["status"], "unavailable")

    def test_batch_one_snapshot_and_one_cost_per_request(self):
        self.jobs.write_text('{"prompt":"a","n":2}\n{"prompt":"b","model":"gpt-image-2.5-flare"}')
        first = api(image(), usage={"input_tokens": 10, "output_tokens": 2000})
        first["data"] *= 2
        second = api(image(), usage={"input_tokens": 5, "output_tokens": 1000})
        with patch.object(cli, "post", side_effect=[first, second]) as send:
            cli.run(self.batch)
        self.assertEqual(send.call_count, 2)
        cli.pricing.prices.assert_called_once_with(offline=False)
        costs = [row["estimated_cost"] for row in self.rows() if "estimated_cost" in row]
        self.assertEqual(len(costs), 2)
        self.assertEqual(costs[1]["model"], "gpt-image-2.5-flare")
        self.assertEqual(self.rows()[-1]["batch_cost"]["total_usd"], "0.090075")

    def test_partial_bill_if_second_request_fails(self):
        self.jobs.write_text('{"prompt":"a"}\n{"prompt":"b"}')
        first = api(image(), usage={"input_tokens": 10, "output_tokens": 2000})
        with (
            patch.object(cli, "post", side_effect=[first, cli.Problem("timeout")]),
            self.assertRaises(cli.Problem),
        ):
            cli.run(self.batch)
        subtotal = self.rows()[-1]["batch_cost"]
        self.assertEqual(subtotal["status"], "partial")
        self.assertEqual(subtotal["responses"], 1)
        self.assertEqual(subtotal["requests_planned"], 2)
        self.assertEqual(subtotal["subtotal_max_usd"], "0.060050")
        self.assertNotIn("total_usd", subtotal)

    def test_batch_failure_preserves_first(self):
        self.jobs.write_text('{"prompt":"a"}\n{"prompt":"b"}\n{"prompt":"c"}')
        with (
            patch.object(cli, "post", side_effect=[api(image()), cli.Problem("timeout")]) as post,
            self.assertRaises(cli.Problem),
        ):
            cli.run(self.batch)
        self.assertEqual(post.call_count, 2)
        self.assertEqual((self.out / "image-01.png").read_bytes(), image())

    def test_transport(self):
        self.http.side_effect = None
        conn = self.http.return_value
        reply = conn.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(api(image())).encode()
        cli.run(self.gen + ["--size", "1024x1024"])
        self.assertEqual(self.http.call_args.args[0], "api.openai.com")
        self.assertTrue(self.http.call_args.kwargs["context"].check_hostname)
        verb, path, body, headers = conn.request.call_args.args
        self.assertEqual((verb, path), ("POST", "/v1/images/generations"))
        self.assertEqual(json.loads(body)["size"], "1024x1024")
        self.assertNotIn(b"test-local", body)
        self.assertEqual(headers["Authorization"], "Bearer test-local")
        conn.close.assert_called_once()

    def test_http_errors_never_retried(self):
        self.http.side_effect = None
        conn = self.http.return_value
        for error in (301, 400, 401, 429, 500):
            conn.reset_mock()
            conn.getresponse.return_value.status = error
            with self.assertRaisesRegex(cli.Problem, str(error)):
                cli.run(self.gen)
            conn.request.assert_called_once()
            conn.getresponse.return_value.read.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_network_redaction(self):
        self.http.side_effect = None
        self.http.return_value.request.side_effect = TimeoutError("test-local")
        with self.assertRaises(cli.Problem) as error:
            cli.run(self.gen)
        self.assertNotIn("test-local", str(error.exception))
        self.http.return_value.request.assert_called_once()
