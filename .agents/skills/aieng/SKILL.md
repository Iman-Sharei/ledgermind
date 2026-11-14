---
name: aieng
description: "Use for any AI engineering / MLOps / RAG / agent / GPU / infra architecture decision. Queries the local hybrid RAG over senior AI-eng curricula (aieng-out/). Treat AI-eng design questions as an aieng query first."
---

# /aieng

Local hybrid RAG over curated senior AI-engineer markdown curricula. Persistent vector + BM25 index in `aieng-out/`, no API key required.

## Usage

```
/aieng                                              # ensure install + build if needed, then orient
/aieng build                                        # sync GitHub MD sources + ingest into aieng-out/
/aieng query "<question>"                           # hybrid retrieve (BM25 + dense + RRF + CRAG)
/aieng query "<question>" --json                    # machine-readable hits for agents
/aieng query "<question>" -k 10                     # more chunks
/aieng query "<question>" --rerank                  # optional cross-encoder (needs [rerank] extra)
/aieng status                                       # index health
/aieng sync                                         # refresh markdown sources only
/aieng install --project --platform cursor          # wire this repo's assistant
```

## What aieng is for

Ground AI-engineering decisions (RAG architecture, agents vs workflows, MLOps, K8s for ML, observability, security) in retrieved citations from:

- `revision-1` senior AI engineer revision guide
- `ai-infra-senior-engineer-learning/lessons`

**When to query:** any task about RAG, embeddings, vector DBs, agents/LangGraph, training/GPU, model optimization, feature stores, GitOps, SRE/SLO for ML, or senior AI-eng trade-offs.

**When not to:** ordinary product code exploration in this repo — use graphify / Read / Grep for that.

## What You Must Do When Invoked

### Fast path — index exists

If `aieng-out/manifest.json` exists (or `AIENG_HOME/manifest.json`), for a natural-language AI-eng question:

```bash
aieng query "<question>" --json
# fallback in this repo: ./bin/aieng query "<question>" --json
```

Ground your answer **only** in returned citations (`source_id`, `rel_path`, `heading_path`, `text`). Quote paths. If scores are weak / empty, broaden terms and re-query once before inventing architecture.

### No index yet

```bash
# Detect interpreter (uv tool / pipx / venv / python3)
if ! command -v aieng >/dev/null 2>&1; then
  if command -v uv >/dev/null 2>&1; then
    uv tool install -e "$(dirname "$(find . -path '*/ai-eng-rag/pyproject.toml' -print -quit 2>/dev/null)")" 2>/dev/null || true
  fi
fi
aieng build
aieng query "<question>" --json
```

If `aieng` is missing, tell the user to install from the project's `ai-eng-rag/` package (`pip install -e ai-eng-rag` or `uv tool install -e ./ai-eng-rag`) then `aieng build`.

### Install into a project (for any assistant)

```bash
aieng install --project --platform cursor
aieng install --project --platform claude
aieng install --project --platform agents
aieng build
```

## Rules for answers

1. Prefer patterns that appear in retrieved chunks; cite `source_id` + file + heading.
2. When sources conflict (e.g. hybrid RAG vs RAGless), state the trade-off and pick for *this* constraint.
3. Do not dump entire markdown files when retrieval exists.
4. Never skip retrieval for “quick” AI-eng architecture guesses when the index is present.
