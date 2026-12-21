# CLI and preferences

Run `python -IB /path/to/gpt-image-api/scripts/image_gen.py` with the arguments below. Use Python 3.11 or newer. On Windows use `py -3` if needed. Install current Pillow in the same environment for live work and edit previews. A virtual environment with `python -m pip install --upgrade Pillow` works with isolated mode. No OpenAI SDK is required.

## Credentials

Set `auth_source` at the top of `~/.config/gpt-image-api/config.toml`. A supplied `--config` replaces that file. Omitted settings use `"env"`. No automatic fallback occurs.

- `"env"` reads `OPENAI_API_KEY` from the CLI process. Inject it via a secret manager. An agent launched before setup may need restarting.
- `"keychain"` requires macOS. In Keychain Access, select login and press Command-N. Add a generic password named `gpt-image-api`, account `OPENAI_API_KEY`, with the API key as the password. Entries in Passwords do not work. The CLI calls `/usr/bin/security` once per live invocation, including batches. Allow once when prompted for your own request. Denial or a 120-second timeout stops the run.

Use `python -IB scripts/image_gen.py auth check` from the installed folder to check local readability. It accepts `--config FILE`, may prompt for Keychain access and prints only the selected source and a success flag on success. No API, pricing, Pillow or image request is involved. A readable token may still be expired or unauthorized. Previews, presets and pricing never request credentials.

Do not put a key in TOML, a command line, chat or a repository. Each live job sends one HTTPS POST to api.openai.com. Organization access, account limits, network permission and API billing apply. No custom hosts, redirects, image downloads or automatic retries of paid calls.

## Costs

Live runs report `estimated_cost` from the response's token counts and [OpenAI Standard prices](https://developers.openai.com/api/docs/pricing.md#image-generation). Input text, input images, explicitly reported eligible cached tokens and output images are priced separately in USD per million tokens. The amount covers **all** outputs in one API request. Each optional prompt record repeats that request's amount. A sequential JSONL run uses Standard rates and adds one `batch_cost` record. Count each response once.

- `estimated` gives `total_usd` and a per-request breakdown. Use the returned decimal strings. A dry run has no usage and cannot give an actual token estimate.
- `range` gives `min_usd` and `max_usd` when edit input tokens lack a text/image split. A text-only generation can use the combined input count.
- `unavailable` means missing or unsupported usage or model data. `partial` covers only priced requests in an incomplete series. An unpriced request may still incur charges.

Estimates use public list prices. Account terms, unreported cache hits, surcharges and credits can change the bill. The direct Images API has no [cached input discount for GPT Image 2.5](https://developers.openai.com/api/docs/guides/image-generation.md#cached-input-pricing). The helper applies 2.6 cache rates only when eligible counts can be attributed to text or images.

Once per run, the helper checks `~/.cache/gpt-image-api/pricing.json`. The first live use and the first use after seven days try an anonymous HTTPS GET of the official Markdown table. No key, prompt, image or usage data accompanies it. A malformed response or connection failure preserves the last good rates or falls back to bundled rates. Check `pricing.source`, `checked_utc`, `stale` and any warning. Automatic retries wait six hours when the failure timestamp can be saved. Use `--offline-pricing` to skip the lookup on a **billable** image command. Use `--dry-run` to stay fully offline.

These commands work without a key, Pillow or a paid request.

```sh
pricing
pricing --offline
pricing --refresh
cost --operation generate --model gpt-image-2.6-sunburst --usage usage.json
cost --operation edit --model gpt-image-2.6-sunburst --usage output/finish.png.json
```

`pricing` follows the normal cache policy. A forced refresh bypasses the cooldown and exits nonzero on failure while displaying fallback rates. `cost` always works offline and reprices a single UTF-8 JSON object up to 512 KiB at local rates. Supply the usage object, a wrapper with `usage`, or the complete `request_usage` record from this CLI. Saved records marked `unavailable` stay unpriced because they may omit invalid fields. Check the original model and usage for these cases. For historical rates, retain the original estimate. A minimal usage file looks like this.

```json
{"input_tokens":147,"output_tokens":2511,"total_tokens":2658}
```

## Saved defaults

Run `presets` to see effective settings offline. To personalize, create `~/.config/gpt-image-api/config.toml` (Windows also uses the home folder). Only include changed fields. Leave other installed files alone.

```toml
preset = "standard"
ratio = "4:5"
format = "webp"
model = "gpt-image-2.6-sunburst"

[presets.standard]
quality = "xhigh"
resolution = "2K"
```

A specifically requested `--config PATH` replaces the personal file. No workspace preferences load automatically. Effective priority is batch row, command flags, user settings, then [bundled settings](presets.toml). For an edit the first input ratio takes priority over a saved ratio. For a new image, the default automatic ratio means square unless the agent infers a composition. Exact `--size` overrides the preset. Specify `--size auto` to let OpenAI decide.

| Preset | Quality | Target | Square | Wide (16:9) |
|---|---|---|---|---|
| draft | medium | 1K | 1024×1024 | 1280×720 |
| standard | high | 2K | 2048×2048 | 2048×1152 |
| pro (default) | xhigh | 2K | 2048×2048 | 2048×1152 |
| ultra | max | 4K | 2880×2880 | 3840×2160 |

Targets are long-edge tiers. Both sides must be multiples of 16 with 655,360 to 8,294,400 total pixels, a maximum edge of 3840 and a ratio from 1:3 to 3:1. The CLI seeks an exact ratio on that grid and approximates unusual ratios when necessary. For a specific pixel contract use `--size 1536x1024` alone. Review the plan before spending.

## Examples

Paths are relative to the working directory. Use `--prompt-file PATH` for sensitive or multiline prompts to avoid exposing text in process arguments. Local text files use UTF-8.

```sh
generate --prompt "A graphite sketch of a pine cone" --preset draft --n 3 --out output/cone --dry-run
generate --prompt-file brief.txt --preset ultra --ratio 9:16 --out output/poster
edit --image photo.png --image paint.png --mask area.png --prompt "Change the masked area of image 1 to the finish in image 2" --out output/finish
generate-batch --input jobs.jsonl --out-dir output/set --dry-run
```

- Choose `--model gpt-image-2.6-sunburst` or `gpt-image-2.6-flare`. Both 2.5 variants work with the same naming pattern. Only 2.6 accepts `--complexity low|medium|high`. The helper leaves it to the API unless requested.
- Override `--quality low|medium|high|xhigh|max|auto`, `--resolution 1K|2K|4K`, `--ratio W:H`, `--background transparent|opaque|auto` and `--format png|webp|jpeg`. Transparency requires PNG or WebP. JPEG or WebP supports `--compression 0` through `100`.
- Edit takes up to 16 PNG, JPEG or WebP inputs in order. Use `--mask` (fully transparent pixels indicate changes) or `--markup` (drawn guidance) with a matching transparent PNG. Local caps are 14 MiB per input, 32 MiB combined and 32 megapixels per still. The API receives original bytes including any embedded metadata and `store=false` to disable stored edit continuation. Other [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data) still apply.
- For distinct prompts use one JSON object per line. Only generation options, `prompt` and a simple output filename are accepted. The whole plan is checked before the first request. Maximum 10 images total. Jobs run sequentially and stop on error. Check already saved items before requesting further work.

```jsonl
{"prompt":"A red ceramic cup","preset":"draft","out":"cup"}
{"prompt":"A blue glass jug","ratio":"4:5","out":"jug"}
```

The CLI prints JSON lines with the plan, saved paths and SHA-256, size and transparency measured from bytes, deviations, reported options and request-level tokens. Missing usage is unknown. `--save-prompt` explicitly persists the private prompt and settings in adjacent JSON files. No overwrites, even on a race. On a timeout or failed save, check usage before any new request. A new image can be billable even if no file was received.

[Image API](https://developers.openai.com/api/docs/guides/image-generation/) · [Prompting](https://developers.openai.com/api/docs/guides/image-prompting?model=gpt-image-2.6)
