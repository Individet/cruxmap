# cruxmap

Two instances of one small local LLM argue opposite sides, check each other against real sources, and try to pin down
**what exactly they disagree about**.

The research question behind it: can debate make a single cheap model solve problems better? **That is not yet shown.**
There is no single-model baseline so far; see `reports/` for what has been observed.

Built by members of [Individet](https://github.com/Individet). For two-sided topics, both sides are meant to get matched
sources (a glossary and primary texts each) and the same model.

## Modes

| mode | goal | example topic |
|---|---|---|
| `converge` (default) | reach a joint statement both can honestly endorse | `topics/archetypes.json` |
| `crux` | map the disputed premises, deepest first, and what one must accept to take each side | `topics/marxism-objectivism.json` |

`crux` mode is new: it has passed the offline flow test, and no full live run has been reviewed yet.

## Run

Needs Python 3.10+, `requests`, and [llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server` on
`127.0.0.1:8080` serving a tool-calling model. The harness was developed with Qwen4-35B-A3B and a 64K context:

```
llama-server -m <model.gguf> --host 127.0.0.1 --port 8080 --alias qwen4 --jinja -c 65536 -np 1
```

```
python debate.py --topic topics/archetypes.json --rounds 8
python debate.py --topic topics/marxism-objectivism.json --rounds 8
python debate.py --topic topics/archetypes.json --rounds 2 --no-thinking --tag smoke   # plumbing test, poor quality
python debate.py --resume runs/<run-dir>
python test_flow.py                                                                    # offline, fake model
```

A full run takes hours on a single consumer GPU.

Each run writes to `runs/<timestamp>-<slug>/`: `transcript.md`, `final.md`, `log.jsonl` (every model call, including
reasoning), `sources/` (every page read) and `state.json`.

## How it works

- **Sources**: the model never touches the network. It asks for a search or a read, and `sources.py` fetches only from
  `ALLOWED_DOMAINS` (Wikipedia, Stanford and Internet encyclopedias of philosophy, OpenAlex, PMC, sacred-texts, the Ayn Rand
  Lexicon and ARI Campus essays, the Marxists Internet Archive). Each page gets a shared id `[S#]`.
- **Checking**: quotations are searched for in the pages actually read, cited sentences get an automatic audit, and the
  results are shown to the other debater and the moderator. Both checks are rough and can raise false alarms.
- **Context control**: each turn's prompt is rebuilt from a ledger, a rolling summary, the source list and the last few turns.
- **Moderator**: a neutral call by the same model updates the ledger and scores convergence (or, in `crux` mode, how
  complete and fair the map is).

## Sources and copyright

This repository contains **code and our own write-ups only**, no third-party texts. When you run it, pages are downloaded to
`runs/` on your machine for reading and citation checking. Many of them are under copyright; `runs/` is git-ignored, and you
should not republish it. You are responsible for following each site's terms and the copyright law that applies to you.
