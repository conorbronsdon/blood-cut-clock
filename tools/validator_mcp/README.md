# Read-only validator tools over MCP

This optional local stdio server exposes five tools to a single trusted client. Each accepts `plans`, a nonempty list of normalized measurements. Input examples and measurement units are in [the validators](../validators/README.md). The server does not open media or retrieve feeds.

| Tool | Sample input |
| --- | --- |
| validate_caption | [Caption cues](../validators/caption/cases.json) |
| validate_clip | [Clip boundaries](../validators/clip/cases.json) |
| validate_audio | [Audio measurements](../validators/audio/cases.json) |
| validate_podcast | [Episode metadata](../validators/podcast/cases.json) |
| validate_sponsor | [Sponsor placement](../validators/sponsor/cases.json) |

## Try it locally

Use the [Linux toolchain](../../docs/setup.md) and Python 3.12. From this directory run:

```sh
env_dir=$(mktemp -d)
python3 -m venv "$env_dir"
source "$env_dir/bin/activate"
python -m pip install -r requirements.txt
bash verify.sh
python podcast_mcp_server.py --bin-root "$(cd ../validators && pwd)"
```

The verifier builds the five native checkers and exercises discovery, acceptance and rejection through a real SDK client. The last command starts the server on stdin and stdout. Configure your client with the absolute virtual environment Python executable, the absolute server script path, `--bin-root` and the absolute validators directory as separate arguments.

For a successful call require `accepted: true`. Each verdict includes its zero-based index. A tool error means the batch could not be assessed. An ordinary rejected plan returns a successful call with `accepted: false`.

## Scope

Use only a trusted local checkout and binaries that other users cannot replace. The client cannot specify a file or executable. Each request spawns one fixed checker with JSON on stdin, a temporary working directory and a minimal environment. The default timeout is 10 seconds. Batches are limited to 256 plans and 64 KiB of serialized input. Size checks happen after decoding a request and after collecting subprocess output. They do not limit transport memory or sandbox a hostile binary. Keep the server local and avoid shared or untrusted clients.
