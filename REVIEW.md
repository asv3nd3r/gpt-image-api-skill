# Source and security review

The 0.3.0 review from 2026-12-20 is supplemented by the 0.4.0 credential review below. This is a review of source and tested behavior. It does not certify the remote service or every client configuration.

## Credential handling in 0.4.0

The CLI reads the configured source only for an explicit local check or a live run after preflight. The default remains the process environment. On macOS the optional Keychain lookup uses a fixed executable, service, account and login keychain path, an empty child environment and no shell. The password travels through a captured pipe into process memory. The CLI discards helper diagnostics and never exports the result. Other programs with permission to use the same Keychain item may still obtain it. Prefer one-time approval. Local access does not establish remote validity.

Offline tests use synthetic credentials and mock the macOS helper. They cover missing entries, denied access, malformed data, timeout, unsupported platforms, no fallback and successful delivery to a simulated request. Historical dependency and scanner findings below apply to the earlier review.

## Provenance

The starting point is [edxeth/imagegen-skill at b834901a](https://github.com/edxeth/imagegen-skill/tree/b834901a3d14ee855797b53c7da2021d236942ac). The [upstream license](https://github.com/edxeth/imagegen-skill/blob/b834901a3d14ee855797b53c7da2021d236942ac/LICENSE.txt) is Apache-2.0. Both the repository and install folder contain that license. This revision has no separate NOTICE file. The modified Python file credits the project and marks changes. New Codex instructions, presets, tests and documentation ship under the same terms. No affiliation with OpenAI or the original maintainer is implied.

## What changed

| Area | Upstream behavior | This distribution |
|---|---|---|
| Discovery | Pi skill named `imagegen` | Codex skill named `gpt-image-api` in a dedicated directory |
| Provider | Configurable SDK base URL, including third-party gateways | Fixed API host and separate public price host, certificate and hostname verification, no redirects |
| Results | Accepts image data or downloads HTTP(S) URLs, including redirects | Bounded JSON response with inline base64 only, decoded as PNG, JPEG or WebP |
| Cost control | Concurrent jobs and retries | Ten outputs maximum, full local batch validation, sequential calls, no paid retries, estimates based on usage |
| Diagnostics | Prints prompt during preview and may include API error details | Plans omit prompts and input bytes. Errors omit server bodies and request headers. |
| Storage | Supports force replacement and optional derivatives | Exclusive creation, fresh output names, byte-preserving writes, optional local prompt record |
| Editing | SDK with file uploads | JSON data URLs with `store=false`, local size and transparency checks |
| Dependencies | OpenAI SDK, optional Pillow | Standard library HTTPS and current Pillow for image validation |

The original runtime did not show hidden shell execution or an unrelated telemetry path in the reviewed revision. Its optional gateways and result downloads have legitimate uses. They are unnecessary for this OpenAI-only workflow. Upstream installation scripts were reviewed as text and are outside the install package. Streaming, animated GIFs, SVG, gateway support and postprocessing are outside this version.

## Checks and residual risks

The pricing helper performs one anonymous HTTPS GET at most per invocation, only for a requested or due refresh. The host and path are fixed. It accepts at most 1 MiB of Markdown or plain text, checks the units, tier, columns, all four models, modalities and decimal bounds, then replaces the cache atomically. The parser treats the page as data. It never executes remote code or follows links. The cache holds public rates, the source URL and verification time. A separate retry marker records a failed refresh. Neither file contains usage or user input.

The official Markdown structure can change. Invalid data triggers a visible fallback to local prices. Offline tests exercise tier confusion, redirects, response limits, cache corruption, write failures, expiry, cooldown, rate changes, token attribution, duplicate accounting, interrupted jobs and partial results. Public estimates cannot verify the customer's billing record. The user controls the local cache and can alter it.

Bandit 1.9.4 flagged two low-severity ignored exceptions in the original file close handlers. The adapted runtime returned no Bandit findings. A pip-audit check of Pillow 13.0.0 returned no known advisories on the review date. Recheck dependencies when updating and keep the local interpreter patched.

The offline suite simulates HTTP successes, failures, invalid replies and a timeout. It checks that no paid request is retried and no response URL is opened. It exercises sample masks, original bytes, real PNG and JPEG decoding, unsupported combinations, output conflicts, path and preference validation, and fresh installations. Run from a clean checkout.

```sh
python -IB -m unittest discover -s tests -v
python -IB tools/build_zip.py --check
```

Run only reviewed code in a trusted working directory. Filesystem permissions, hostile changes to parent directories, the local certificate store and active Python dependencies remain trust boundaries. The CLI cannot prevent its caller from logging arguments. Use local prompt files for private text. Only send images authorized for processing, including any embedded EXIF metadata. A network timeout or failed save can occur after billing. Inspect existing outputs and account usage before requesting another generation.

The helper verifies dimensions and format, never artistic fidelity. Its `store=false` choice disables stored edit continuation. For retention and access policies see [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).
