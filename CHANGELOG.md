# Changelog

## 0.4.4 · 2026-12-26

- On Ubuntu, check both guides and compare the install ZIP byte for byte with a fresh build by Skill Publisher 0.8.1.
- Give each build a distinct output key. Require a successful matrix and matching SHA-256 values. Identify missing or malformed digests by build.
- Keep the install ZIP identical to 0.4.3.

## 0.4.3 · 2026-12-26

- Use `ZIP_STORED` for the install archive. The ZIP is larger and has a new checksum. Installed files are identical to 0.4.2.
- Compare ZIP SHA-256 across Ubuntu, macOS and Windows. Fail the comparison for missing, malformed or different hashes.
- Pin the bilingual guide check to Skill Publisher 0.8.0.

## 0.4.2 · 2026-12-26

- Show how to plan two JSONL jobs offline with `--out-dir` and distinguish it from `--out` for single jobs in both guides.
- Pin the Linux README audit to Skill Publisher 0.7.2 and verify the checked-out commit.
- Keep the installed files and ZIP identical to 0.4.1. The CLI still reports 0.4.0.

## 0.4.1 · 2026-12-26

- Add matching English and Russian guides with language links, an offline first request, 14 prompts and five follow-up conversations per language.
- Keep the interactive preset comparison and its four previews. Separate offline planning from paid requests and explain usage estimates.
- Check both guides in the Linux CI job with Skill Publisher 0.7.1.
- Documentation release only. All seven installed files, the CLI version (0.4.0) and the install ZIP are unchanged.

## 0.4.0 · 2026-12-21

- Select macOS login Keychain with `auth_source = "keychain"` in personal settings. Existing users and CI keep the `env` default. A failed lookup never switches accounts.
- Run `auth check` to confirm local credential readability without displaying the key, calling OpenAI or generating an image.
- Document Keychain Access setup, permission prompts and migration. Add offline tests for credential selection, denial, timeout and isolated installs.

## 0.3.0 · 2026-12-20

- Report usage-based USD estimates for generation and edits, per-request breakdowns and one total for sequential jobs. Show ranges for unsplit edit inputs and identify missing or partial data.
- Refresh validated OpenAI Standard prices on first use and after seven days. Keep last known rates and a bundled fallback. Defer automatic retries for six hours after a failed update.
- Add `pricing`, `pricing --refresh`, `pricing --offline`, offline `cost` replay and `--offline-pricing` for live image calls. Dry runs stay offline. Existing presets and personal settings are unchanged.

## 0.2.0 · 2026-12-20

- Rename the skill from `gpt-image` to `gpt-image-api` and the repository to `gpt-image-api-skill`. Update the installation folder, invocation, personal configuration path, output folder and ZIP. Model IDs and preset values stay unchanged.

## 0.1.0 · 2026-12-20

- Add a Codex skill for generating and editing still images with the OpenAI Images API. Preserve the separate built-in imagegen skill.
- Add Draft, Standard, Pro and Ultra, personal TOML preferences, ratio-aware dimensions, masks and multi-image references.
- Validate batch jobs before spending, protect existing outputs and compare API settings with decoded image files. Save prompt records only on request.
- Limit requests to the official HTTPS host. Disable remote result downloads, stored edit continuation and automatic retries.
- Include offline tests and a repeatable installation ZIP with the Apache-2.0 license.
