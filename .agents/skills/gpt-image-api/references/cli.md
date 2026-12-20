# CLI and preferences

Run `python -IB /path/to/gpt-image-api/scripts/image_gen.py` with the arguments below. Use Python 3.11 or newer. On Windows use `py -3` if needed. Install current Pillow in the same environment for live work and edit previews. A virtual environment with `python -m pip install --upgrade Pillow` works with isolated mode. No OpenAI SDK is required.

Set `OPENAI_API_KEY` in the environment of the process that runs the agent, using a local secret manager or your shell. Restart the agent if it was running before setup. Do not put a key in TOML, a command line, chat or a repository. The helper sends one HTTPS request per job directly to api.openai.com. Organization access, account limits, network permission and API billing apply. No custom hosts, retries, URL inputs or remote downloads.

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
