# mcp-server-colab-exec-pro

<!-- mcp-name: io.github.pdwi2020/mcp-server-colab-exec-pro -->

A fork of `mcp-server-colab-exec` with production-oriented orchestration features:

- **Persistent session** (reuse warm runtime/kernel across jobs)
- **Warm runtime** tool (pre-allocate L4/T4 and keep alive)
- **Queue job execution** (submit + poll/list)
- **Smart retry** for transient Colab allocation errors (429/500/503), including L4 shape fallback

Like the upstream server, it allocates Google Colab GPU runtimes (T4/L4) and executes Python code for MCP clients (Claude Code, Claude Desktop, Gemini CLI, Cline, etc.).

## Prerequisites

- Python 3.10+
- A Google account with access to [Google Colab](https://colab.research.google.com)
- On first run, a browser window opens for OAuth2 consent. The token is cached at `~/.config/colab-exec/token.json` for subsequent runs.

## Installation

Local development install:

```bash
git clone <your-fork-url> mcp-server-colab-exec-pro
cd mcp-server-colab-exec-pro
pip install -e .
```

Run server:

```bash
mcp-server-colab-exec
```

## Configuration

### Claude Code

Add to your project's `.mcp.json` or `~/.claude/.mcp.json`:

```json
{
  "mcpServers": {
    "colab-exec": {
      "command": "mcp-server-colab-exec"
    }
  }
}
```

Or via the CLI:

```bash
claude mcp add colab-exec mcp-server-colab-exec
```

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "colab-exec": {
      "command": "mcp-server-colab-exec"
    }
  }
}
```

### Gemini CLI

```bash
gemini mcp add colab-exec -- mcp-server-colab-exec
```

## Tools

### New orchestration tools (pro)

- `colab_warm_runtime(accelerator="L4", ttl_seconds=3600, max_retries=8)`
- `colab_runtime_status()`
- `colab_release_runtime()`
- `colab_execute_persistent(code, accelerator="L4", timeout=300, ttl_seconds=3600, max_exec_retries=2)`
- `colab_queue_submit(code, accelerator="L4", timeout=300, ttl_seconds=3600)`
- `colab_queue_status(job_id)`
- `colab_queue_list(limit=20)`

### Existing execution tools (cold run)

### `colab_execute`

Execute inline Python code on a Colab GPU runtime.

| Parameter     | Type   | Default | Description                              |
|---------------|--------|---------|------------------------------------------|
| `code`        | string | —       | Python code to execute (required)        |
| `accelerator` | string | `"T4"` | GPU type: `"T4"` (free) or `"L4"` (premium) |
| `timeout`     | int    | `300`   | Max execution time in seconds            |

Returns JSON with per-cell output, errors, and stderr.

### `colab_execute_file`

Execute a local `.py` file on a Colab GPU runtime.

| Parameter     | Type   | Default | Description                              |
|---------------|--------|---------|------------------------------------------|
| `file_path`   | string | —       | Path to a local `.py` file (required)    |
| `accelerator` | string | `"T4"` | GPU type: `"T4"` (free) or `"L4"` (premium) |
| `timeout`     | int    | `300`   | Max execution time in seconds            |

### `colab_execute_notebook`

Execute code and collect all generated artifacts (images, CSVs, models, etc.).

| Parameter     | Type   | Default | Description                              |
|---------------|--------|---------|------------------------------------------|
| `code`        | string | —       | Python code to execute (required)        |
| `output_dir`  | string | —       | Local directory for downloaded artifacts (required) |
| `accelerator` | string | `"T4"` | GPU type: `"T4"` (free) or `"L4"` (premium) |
| `timeout`     | int    | `300`   | Max execution time in seconds            |

Artifacts are downloaded as a zip and extracted into `output_dir`.

## Examples

**Check GPU availability:**
```
colab_execute(code="import torch; print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0))")
```

**Run nvidia-smi:**
```
colab_execute(code="import subprocess; print(subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout)")
```

**Train a model and download weights:**
```
colab_execute_notebook(
    code="import torch; model = torch.nn.Linear(10, 1); torch.save(model.state_dict(), '/tmp/model.pt')",
    output_dir="./outputs"
)
```

## Authentication

On first use, the server opens a browser window for Google OAuth2 consent. The access token and refresh token are cached at `~/.config/colab-exec/token.json`. Subsequent runs use the cached token and refresh it automatically.

The OAuth2 client credentials are the same ones used by the official Google Colab VS Code extension (`google.colab@0.3.0`). They are intentionally public.

## Troubleshooting

**"GPU quota exceeded"** — Colab has usage limits. Wait and retry, or use a different Google account.

**"Timed out creating kernel session"** — The runtime took too long to start. Retry — Colab sometimes has delays during peak usage.

**"Authentication failed"** — Delete `~/.config/colab-exec/token.json` and re-authenticate.

**OAuth browser window doesn't open** — Ensure you're running in an environment with a browser. For headless servers, authenticate on a machine with a browser first and copy the token file.

## License

MIT
