# invoicegate

Reads Brazilian NF-e invoices from a PDF or a photo, checks the fields in code and sends only the doubtful ones to a person. It also measures how many errors get past the checks.

**If you have the invoice's XML, use the XML.** This is for when only the PDF or the photo is left.

Status: early. Only the short test below exists. See the [decisions](docs/decisions.md).

## Short test

Reads 10 fictional invoices with a local vision model and says whether it is good enough to build on. It needs [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com), and downloads a 6.2 GB model. The model passed it once, with no margin: see the [result](docs/decisions.md#stage-0-short-test-result-2026-12-27).

Quit Ollama if it is already running, then start it with a larger context. On Windows (PowerShell):

```powershell
$env:OLLAMA_CONTEXT_LENGTH=16384; ollama serve
```

On macOS or Linux:

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

In another terminal, in the project's folder:

```bash
ollama pull qwen3-vl:8b-instruct
```

```bash
uv run invoicegate probe
```

The invoices and every raw answer go to `data/probe/`.

## Development

```bash
uv run pytest
```

MIT license.
