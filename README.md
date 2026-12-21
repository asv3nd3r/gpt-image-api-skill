# GPT Image API Skill for AI Agents

[![Apache 2.0 License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)
[![Offline tests](https://github.com/asv3nd3r/gpt-image-api-skill/actions/workflows/offline.yml/badge.svg?branch=main)](https://github.com/asv3nd3r/gpt-image-api-skill/actions/workflows/offline.yml)

Ask **Codex** for a photo, a transparent product cutout or a precise edit through the [OpenAI Images API](https://developers.openai.com/api/docs/guides/image-generation/). Save your preferences once. Each live request uses your own API billing and reports an estimated USD cost when usage is available. The built-in `imagegen` stays installed separately.

[**Compare all four presets →**](https://asv3nd3r.github.io/gpt-image-api-skill/) · 12 original images, synchronized zoom, a blind test and estimated costs.

## Install

Run this in your project. Add `--global` for all projects.

```sh
npx skills add asv3nd3r/gpt-image-api-skill --skill gpt-image-api --agent codex --copy
```

**Requirements** · Python 3.11+ and a current [Pillow](https://pypi.org/project/pillow/) installation for image inspection. Use `python -m pip install --upgrade Pillow` in your active virtual environment. For live calls, [choose environment or macOS Keychain](#credentials). The bundled command talks to OpenAI directly and needs no SDK. You can preview generation settings offline without a key or Pillow.

**Installer** · [Skills CLI](https://github.com/vercel-labs/skills) 1.11.0 uses Node.js 22.20+ and npm. A manual copy or install ZIP works without Node.js.

Or paste this into your agent.

```text
Install https://github.com/asv3nd3r/gpt-image-api-skill for this project.
Copy .agents/skills/gpt-image-api with all subfolders into .agents/skills/.
Keep existing installations intact. Verify Python 3.11+ and Pillow.
From the installed folder run python -IB scripts/image_gen.py presets.
Do not read API keys or make a paid request.
```

Try a preview first.

> Use $gpt-image-api to plan an ultra-wide photo of a blue ceramic camera for a 16:9 video thumbnail. Show the Ultra settings without generating an image.

Expect one 3840×2160 PNG at `max` quality with the original preferences. For an actual image, ask for the same picture through GPT Image and specify a fresh output name.

<details>
<summary>Manual installation, other clients and upgrades</summary>

Copy [the complete skill folder](.agents/skills/gpt-image-api) or extract the enclosing `gpt-image-api/` folder from `gpt-image-api-skill.zip`. The path should end in `gpt-image-api/SKILL.md`. Choose a single destination. The supported target for this version is Codex. The additional paths are provided for people testing compatible clients.

| Agent | Project | Personal | Invocation |
|---|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | `~/.agents/skills/` | `$gpt-image-api` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` | `/gpt-image-api` |
| [Antigravity](https://antigravity.google/docs/skills) | `.agents/skills/` | `~/.gemini/config/skills/` | `/gpt-image-api` in CLI |

**Upgrading from 0.1.0** · Move the old `gpt-image` folder outside your skills directory before installing. If you saved preferences, copy `~/.config/gpt-image/config.toml` to `~/.config/gpt-image-api/config.toml` without replacing existing settings. Leave the built-in `imagegen` intact.

On Windows, `~` means your user profile. Use `py -3` if needed. To upgrade, preserve any local changes outside the installation, replace the entire folder and start a new chat. Run `python -IB scripts/image_gen.py --version` from that folder to check for `0.4.0`.

</details>

## Credentials

Previews and pricing work without credentials. For live images, choose one source. The CLI never switches sources after a failed lookup.

**Environment (default)** · Existing installs, Linux, Windows and CI can keep using `OPENAI_API_KEY`. Inject it via your secret manager into the process running the CLI. Restart the agent if it needs to inherit a new variable. Child processes can inherit environment secrets.

**macOS Keychain** · To keep the key out of the agent's environment, follow these steps.

1. Open **Keychain Access** in Spotlight. If macOS offers Passwords, continue to Keychain Access. A website login saved in Passwords will not match this lookup.
2. Select the **login** keychain and [press Command-N](https://support.apple.com/guide/keychain-access/kyca699a9058/mac) to add a password item. Enter `gpt-image-api` as the item name, `OPENAI_API_KEY` as the account and your API key in the password field. Click **Add**.
3. Create `~/.config/gpt-image-api/config.toml` if needed. Add the line below at the top, before any table headers. Keep your other preferences. Only the source name belongs here.

```toml
auth_source = "keychain"
```

4. From the installed skill folder, run this local check with Python 3.11+. If prompted for access by `security`, [allow once](https://support.apple.com/guide/mac-help/kychn002/mac) for a request you started. A permanent grant to the utility can also apply to other callers.

```sh
python3 -IB scripts/image_gen.py auth check
```

Expect `{"source": "keychain", "readable": true}`. This reads the selected credential and checks for a nonempty printable token without spaces. It never prints the key, contacts OpenAI or verifies account access, billing or validity. A failed check exits with an error. Check the item type, login keychain, spelling and access permissions. To switch back, set `auth_source = "env"`.

**Upgrading** · If you previously used a local Keychain patch, set `auth_source = "keychain"` before replacing the old skill. The same item works without re-entry. An explicit `--config` replaces the personal file, so include the setting there too.

## Choose a preset

| Preset | Quality | 16:9 output | Example prompt |
|---|---|---|---|
| Draft | medium | 1280×720 | “Use GPT Image for three draft variations of a travel poster.” |
| Standard | high | 2048×1152 | “Use GPT Image Standard for a product shot with a transparent background.” |
| **Pro** | **xhigh** | **2048×1152** | “Через GPT Image сделай обложку ролика о ночном Токио.” |
| Ultra | max | 3840×2160 | “Use GPT Image Ultra to change only the glaze in this photograph to red.” |

The default is one PNG with `gpt-image-2.6-sunburst` and Pro. The agent can infer the intended composition. Without a ratio, the CLI uses a square for generation and the first image's proportions for edits. Ultra square reaches 2880×2880 under the API pixel limit. An exact `--size` takes precedence over a preset.

For persistent preferences create `~/.config/gpt-image-api/config.toml` outside the installed skill. For example, use these two lines for vertical Ultra by default.

```toml
preset = "ultra"
ratio = "9:16"
```

Run `presets` to see the combined settings. [CLI examples and preferences](.agents/skills/gpt-image-api/references/cli.md) cover model choice, per-preset overrides, masks, compression, prompt files and JSONL batches.

## Example results

[**Open the interactive benchmark**](https://asv3nd3r.github.io/gpt-image-api-skill/) · [Tokyo at night](https://asv3nd3r.github.io/gpt-image-api-skill/#tokyo) · [Watch engraving](https://asv3nd3r.github.io/gpt-image-api-skill/#watch) · [Cyrillic coffee label](https://asv3nd3r.github.io/gpt-image-api-skill/#coffee) · [Русская версия](https://asv3nd3r.github.io/gpt-image-api-skill/ru.html)

| Draft | Standard | Pro | Ultra |
|:---:|:---:|:---:|:---:|
| [![Tokyo at night, Draft](docs/preview/tokyo-draft.webp)](https://asv3nd3r.github.io/gpt-image-api-skill/#tokyo) | [![Tokyo at night, Standard](docs/preview/tokyo-standard.webp)](https://asv3nd3r.github.io/gpt-image-api-skill/#tokyo) | [![Tokyo at night, Pro](docs/preview/tokyo-pro.webp)](https://asv3nd3r.github.io/gpt-image-api-skill/#tokyo) | [![Tokyo at night, Ultra](docs/preview/tokyo-ultra.webp)](https://asv3nd3r.github.io/gpt-image-api-skill/#tokyo) |
| 1024 × 1024 | 2048 × 2048 | 2048 × 2048 | 2880 × 2880 |
| ≈ $0.0446 | ≈ $0.1081 | ≈ $0.1914 | ≈ $0.7127 |

Try **Crosswalk** at 4× to inspect taxi lights and road markings. Compare Standard and Pro at the same resolution, or hide the prices with **Blind test**. The thumbnails above link to the full comparison.

GPT Image 2.6 Sunburst generated one independent image per preset with the same prompt for each scene. Composition varies. The 12 images cost an estimated **$3.17** based on returned token usage and Standard rates checked on 2026-12-21. Actual charges may differ.

### Preview sizes offline

A 16:9 Pro plan has 2,359,296 pixels. Ultra has 8,294,400 pixels, about 3.52 times as many. Pixel count measures output size. For detail or cost comparisons, inspect the image and API usage from each request. Reproduce the measurements offline from the repository root.

```sh
python -IB .agents/skills/gpt-image-api/scripts/image_gen.py generate --prompt "Blue ceramic camera" --preset pro --ratio 16:9 --dry-run
python -IB .agents/skills/gpt-image-api/scripts/image_gen.py generate --prompt "Blue ceramic camera" --preset ultra --ratio 16:9 --dry-run
```

The plan contains the resolved model, settings and file paths. A live run also reports actual dimensions, format, transparency, SHA-256, observed differences and available usage per request. Remove `--dry-run` only when ready to pay.

## Automatic cost estimates

Generation and editing return `estimated_cost` in USD. The CLI uses the actual token counts in each response, with separate rates for text input, image input, eligible cached input and image output. For example, 147 text tokens and 2,511 image output tokens cost about **$0.076065** at the December 20, 2026 Standard rates for GPT Image 2.6 Sunburst. Multiple images in one response share that request's total. JSONL runs add a `batch_cost` summary.

An edit with only a combined input count gets a range. A missing usage record produces `unavailable`. An interrupted series can show a partial subtotal. Estimates exclude account-specific adjustments and unreported discounts. Check your OpenAI billing record for actual charges.

The first live use checks [OpenAI's public price table](https://developers.openai.com/api/docs/pricing.md#image-generation) and caches the validated Standard rates for **seven days**. The next use after expiry checks again. If the check fails, the CLI warns and uses saved or bundled prices. It waits six hours before another automatic attempt. No background job runs. The [cost guide](.agents/skills/gpt-image-api/references/cli.md#costs) explains the cache, limitations and flags.

Ask Codex to “refresh the GPT Image API prices” or “use $gpt-image-api to price the saved generation usage in usage.json offline”. From the installed folder these checks need no key and make no image requests.

```sh
python -IB scripts/image_gen.py pricing --offline
python -IB scripts/image_gen.py pricing --refresh
python -IB scripts/image_gen.py cost --operation generate --model gpt-image-2.6-sunburst --usage usage.json
```

## Limits and data handling

- The CLI sends the key, prompt and selected edit inputs, including embedded metadata, only to `https://api.openai.com`. Edits request `store=false`. No alternate API endpoints, image downloads, redirects or automatic retries of paid requests. Review [data controls](https://developers.openai.com/api/docs/guides/your-data) before sending sensitive material.
- Price checks use a separate anonymous GET to `https://developers.openai.com/api/docs/pricing.md`. They include no credentials, prompts, images or token counts. Use `--offline-pricing` on a live command to skip this check. Image calls remain billable. A `--dry-run` makes no network requests.
- Keep credentials out of prompts and config files. The CLI never reads the clipboard. Prompts in command arguments may be visible to other local processes. Use `--prompt-file` for private text. Only `--save-prompt` writes a separate prompt record. Keep outputs, logs and metadata out of public repositories.
- Still PNG, JPEG and WebP only. Maximum 10 outputs per run, 16 edit images, 14 MiB per file and 32 MiB combined. Jobs run sequentially. A batch stops on failure and preserves completed files. Existing destinations fail before payment. A collision during generation uses a numbered sibling.
- The default output is `output/gpt-image-api/image.png`. Set `--out` for subsequent runs. A timeout can still incur charges. Check your usage before submitting again.

## Development

With Pillow installed, run the offline tests and repeatable ZIP build check. The test suite uses synthetic images, replaces the network transport and exercises fresh directory and archive installs. CI needs no OpenAI credentials.

```sh
python -IB -m unittest discover -s tests -v
python -IB tools/build_zip.py --check
python -IB tools/build_zip.py
```

The last command writes `gpt-image-api-skill.zip` once in the current directory. It includes the seven installation files under `gpt-image-api/`. Use [Skill Publisher](https://github.com/asv3nd3r/skill-publisher) with `--client codex --asset gpt-image-api-skill.zip` for manifest and release checks.

With a sibling checkout of Skill Publisher, prepare the distribution in a fresh directory.

```sh
python -IB ../skill-publisher/.agents/skills/skill-publisher/scripts/publish.py prepare . --strict --repo asv3nd3r/gpt-image-api-skill --client codex --asset gpt-image-api-skill.zip --version 0.4.0 --out ../candidate
```

Based on [edxeth/imagegen-skill v2.0.0](https://github.com/edxeth/imagegen-skill/tree/b834901a3d14ee855797b53c7da2021d236942ac) under Apache-2.0. This independent adaptation keeps the image checks, output protection and batch planning approach, with Codex instructions, personal presets and a narrower OpenAI-only transport. See the [review and scope](REVIEW.md).

[License](LICENSE) · [Changelog](CHANGELOG.md)
