# Changelog

## 0.2.0 · 2026-12-20

- Rename the skill from `gpt-image` to `gpt-image-api` and the repository to `gpt-image-api-skill`. Update the installation folder, invocation, personal configuration path, output folder and ZIP. Model IDs and preset values stay unchanged.

## 0.1.0 · 2026-12-20

- Add a Codex skill for generating and editing still images with the OpenAI Images API. Preserve the separate built-in imagegen skill.
- Add Draft, Standard, Pro and Ultra, personal TOML preferences, ratio-aware dimensions, masks and multi-image references.
- Validate batch jobs before spending, protect existing outputs and compare API settings with decoded image files. Save prompt records only on request.
- Limit requests to the official HTTPS host. Disable remote result downloads, stored edit continuation and automatic retries.
- Include offline tests and a repeatable installation ZIP with the Apache-2.0 license.
