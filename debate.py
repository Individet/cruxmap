"""Two-debater harness on top of a single local llama-server (Qwen4).

Usage:
    python debate.py --topic topics/archetypes.json --rounds 8
    python debate.py --topic topics/archetypes.json --rounds 2 --no-thinking   # fast smoke test
    python debate.py --resume runs/<dir>

Design notes
- One model serves both debaters; only the system prompt and the assembled context differ.
- Each turn the prompt is rebuilt from: ledger (agreed/disputed/concessions), rolling summary of
  older turns, source register, and the last few turns verbatim. Nothing grows without bound.
- A neutral moderator call updates the ledger after every round and judges convergence.
- Sources come only from sources.py (allowlist). The model asks, the harness fetches.
- Everything is logged: runs/<dir>/log.jsonl (all calls incl. reasoning), transcript.md, final.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import requests

import crux
import quotes
import sources

SERVER = "http://127.0.0.1:8080/v1/chat/completions"
CTX = 65536
VERBATIM_TURNS = int(__import__('os').environ.get('DEBATE_VERBATIM', 4))  # most recent turns kept word for word
MAX_TOOL_ROUNDS = 5         # tool-call iterations per debater turn
MAX_TURN_TOKENS = 16000     # reasoning + answer
MIN_ROUNDS_BEFORE_CLOSING = 4
HERE = Path(__file__).parent


def unverified_quotes(text: str, registry) -> list[str]:
    """Quotations (>= 6 words) in `text` that appear in none of the sources read so far.

    Not proof of fabrication (a quote may come from an unread page) but a strong prompt for the other debater and
    the moderator to check.
    """
    docs = [registry.text(sid) for sid in registry.items]
    return [q for q in quotes.quoted_spans(text, 6) if not any(quotes.find(q, d) for d in docs)]


def est_tokens(text: str) -> int:
    return int(len(text) / 3.5) + 1


def strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"<tool_call>.*?</tool_call>", "", text, flags=re.S)   # stray tool markup is never an answer
    return re.sub(r"</?tool_call>", "", text).strip()


# ------------------------------------------------------------------ prompts

SHARED_RULES = """You are taking part in a structured, good-faith debate with one other debater. Both of you are the same kind of AI model, \
given different starting positions. The aim is NOT to win. The aim is to work out what is most likely true and, if the evidence \
and arguments allow it, to reach a joint position that both of you can honestly endorse.

Rules:
1. Start from your assigned position, but treat it as a hypothesis. Defend it as strongly and honestly as the evidence allows. In your OPENING turn defend your assigned position at full strength, including its best-supported form; do not pre-emptively retreat to a weaker thesis. Concessions come later, in response to the other side's arguments and evidence, and each one must be earned.
2. Evidence: use the tools (search_sources, read_source) to consult reference works. Cite what you have actually read as [S#]. \
Anything from your own background knowledge must be flagged "(from memory, unverified)". Never invent quotations, scholars, \
studies or page contents. If the other debater cites [S#] and you doubt the claim, re-read that source with read_source.
3. Engage the other side's strongest point directly (steelman first, then rebut). Do not repeat earlier arguments. Each turn must \
advance the discussion: new evidence, a new argument, a sharper distinction, or a concession.
4. Concede when, and only when, the other side has earned it, and say why. Do not agree out of politeness and do not hold out out of \
pride. Agreement produced by mutual politeness is worthless; agreement produced by evidence is the goal.
5. Prefer precise claims to sweeping ones. Distinguish different phenomena (single motifs, narrative structures, rituals, \
beliefs) and different mechanisms (common descent, diffusion, independent invention from shared cognition or environment, \
chance, ...). A good joint position may partition which mechanism explains what, or may be a third account neither of you started with.
6. Be concise: 300-600 words of argument per turn, plain prose, no flattery, no meta-commentary about being an AI."""

STATE_FORMAT = """After your argument, end with exactly this block (it is machine-read):
=== STATE ===
POSITION: <your current position in 1-2 sentences>
CONCEDED: <points you have conceded so far, semicolon-separated, or "none">
STILL DISPUTED: <the 1-3 points that still separate you from the other debater>
CONVERGENCE: <integer 0-10: how close do you honestly think the two of you are to a position you could both endorse>
PROPOSE_JOINT: <yes or no: do you think it is time to draft a joint statement>"""

MODERATOR_SYSTEM = """You are a neutral moderator of a debate between two AI debaters, A and B. You never take a side. \
You maintain the record and judge the quality of the debate honestly and critically. Answer in English."""


def system_prompt(name: str, position: str, rules: str = SHARED_RULES) -> str:
    return f"{rules}\n\nYou are {name}.\nYour starting position: {position}"


# ------------------------------------------------------------------ LLM client

class LLM:
    def __init__(self, log_path: Path, thinking: bool = True):
        self.log_path = log_path
        self.thinking = thinking
        self.used = 0          # completion tokens so far

    def chat(self, messages, role, tools=None, thinking=None, max_tokens=None, meta=None):
        thinking = self.thinking if thinking is None else thinking
        prompt_est = est_tokens(json.dumps(messages))
        budget = max(1000, min(MAX_TURN_TOKENS, CTX - prompt_est - 1500))
        payload = {
            "model": "qwen4",
            "messages": messages,
            "max_tokens": min(max_tokens or budget, budget),
            "chat_template_kwargs": {"enable_thinking": bool(thinking)},
        }
        if tools:
            payload["tools"] = tools
        t0 = time.time()
        r = requests.post(SERVER, json=payload, timeout=(30, 7200))
        r.raise_for_status()
        data = r.json()
        secs = time.time() - t0
        choice = data["choices"][0]
        msg = choice["message"]
        usage = data.get("usage", {})
        self.used += usage.get("completion_tokens") or 0
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "role": role,
            "secs": round(secs, 1),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "finish_reason": choice.get("finish_reason"),
            "thinking": bool(thinking),
            "tool_calls": [
                {"name": c["function"]["name"], "args": c["function"]["arguments"]} for c in msg.get("tool_calls") or []
            ],
            "reasoning": msg.get("reasoning_content") or "",
            "content": msg.get("content") or "",
            **(meta or {}),
        }
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        tps = (usage.get("completion_tokens") or 0) / secs if secs else 0
        print(f"    [{role}] {usage.get('prompt_tokens')} in / {usage.get('completion_tokens')} out, {secs:.0f}s, {tps:.1f} tok/s, "
              f"{choice.get('finish_reason')}, tools={len(entry['tool_calls'])}", flush=True)
        return msg, choice.get("finish_reason")


# ------------------------------------------------------------------ state

@dataclass
class Topic:
    question: str
    a_name: str
    a_position: str
    b_name: str
    b_position: str
    slug: str = "debate"
    a_hints: str = ""
    b_hints: str = ""
    mode: str = "converge"   # or "crux": map disagreements instead of seeking agreement

    @property
    def hints(self) -> dict:
        return {"A": self.a_hints, "B": self.b_hints}


@dataclass
class State:
    turns: list = field(default_factory=list)       # {"n","speaker","text","state","tools"}
    folded: int = 0                                  # how many turns are already inside `summary`
    summary: str = ""
    ledger: dict = field(default_factory=dict)
    round: int = 0
    closing_attempts: int = 0
    agreed: bool = False
    joint_statement: str = ""
    mod_history: list = field(default_factory=list)


def render_ledger(ledger: dict) -> str:
    if not ledger:
        return "(empty - debate has just begun)"
    out = []
    for key, title in (("agreed", "Agreed"), ("disputed", "Disputed"), ("open_questions", "Open questions")):
        items = ledger.get(key) or []
        out.append(f"{title}:\n" + ("\n".join(f"  - {i}" for i in items) if items else "  (none)"))
    if ledger.get("cruxes"):
        out.append("Cruxes (deepest first):\n" + "\n".join(
            f"  - [{c.get('level')}, {c.get('status')}] {c.get('premise')} | A: {c.get('A')} | B: {c.get('B')} | rests on: {c.get('rests_on')}"
            for c in ledger["cruxes"]))
    if ledger.get("equivocations"):
        out.append("Words in two senses:\n" + "\n".join(
            f"  - {e.get('word')} | A: {e.get('A')} | B: {e.get('B')}" for e in ledger["equivocations"]))
    conc = ledger.get("concessions") or []
    out.append("Concessions:\n" + ("\n".join(f"  - {c.get('by')}: {c.get('what')} (grounds: {c.get('grounds')})" for c in conc) if conc else "  (none)"))
    return "\n".join(out)


def parse_state_block(text: str) -> tuple[str, dict]:
    body, sep, tail = text.partition("=== STATE ===")
    if not sep:                       # model forgot the block: look for the fields anywhere, tolerating bold/markdown
        tail = text
    st = {}
    for key in ("POSITION", "CONCEDED", "STILL DISPUTED", "CONVERGENCE", "PROPOSE_JOINT"):
        m = re.search(rf"^[\s*#>-]*{key}[\s*]*:[\s*]*(.*)$", tail, re.M | re.I)
        st[key] = m.group(1).strip().strip("*") if m else ""
    if not st["CONVERGENCE"]:
        m = re.search(r"convergence\W{0,6}(\d+)\s*(?:/\s*10)?", text, re.I)
        st["CONVERGENCE"] = m.group(1) if m else ""
    m = re.search(r"\d+", st["CONVERGENCE"])
    st["conv"] = min(10, int(m.group())) if m else None
    st["propose"] = st["PROPOSE_JOINT"].lower().startswith("y")
    return body.strip(), st


def recover_draft(final: str, drafts: list) -> str:
    """The model sometimes writes its argument next to a tool call and then sends only a short addendum or the STATE block.

    If a draft of argument length exists and the final message is not itself a full argument, join the two.
    """
    prose, sep, tail = final.partition("=== STATE ===")
    prose = prose.strip()
    best = max(drafts, key=len, default="").partition("=== STATE ===")[0].strip()
    if len(best) < 1200 or len(prose) >= 2000 or best in prose:   # short drafts are planning notes; long finals are complete
        return final
    return "\n\n".join(x for x in (best, prose) if x) + ("\n" + sep + tail if sep else "")


def extract_json(text: str):
    text = strip_think(text)
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    cand = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(cand)


# ------------------------------------------------------------------ the debate

class Debate:
    def __init__(self, topic: Topic, run_dir: Path, llm: LLM, max_rounds: int):
        self.topic, self.dir, self.llm, self.max_rounds = topic, run_dir, llm, max_rounds
        self.reg = sources.Registry(run_dir / "sources")
        self.tools = sources.Tools(self.reg)
        self.state = State()
        self.ov = crux.PROMPTS if topic.mode == "crux" else {}   # prompt overrides
        self.names = {"A": topic.a_name, "B": topic.b_name}
        self.positions = {"A": topic.a_position, "B": topic.b_position}

    # ---- persistence
    def save(self):
        (self.dir / "state.json").write_text(json.dumps(self.state.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")
        self.write_transcript()

    def load(self):
        d = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
        self.state = State(**d)

    def write_transcript(self):
        s = self.state
        lines = [f"# {self.topic.question}\n", f"A = {self.topic.a_name}: {self.topic.a_position}\n",
                 f"B = {self.topic.b_name}: {self.topic.b_position}\n"]
        for t in s.turns:
            tools = f"  \n*tools: {', '.join(t['tools'])}*" if t.get("tools") else ""
            lines.append(f"\n---\n\n## Turn {t['n']} - {t['speaker']} ({t.get('kind', 'argument')}){tools}\n\n{t['text']}\n")
            if t.get("state"):
                lines.append("\n> " + "\n> ".join(f"{k}: {v}" for k, v in t["state"].items() if k.isupper() or k == "STILL DISPUTED") + "\n")
        lines.append("\n---\n\n## Ledger\n\n```\n" + render_ledger(s.ledger) + "\n```\n")
        lines.append("\n## Sources\n\n" + self.reg.listing() + "\n")
        (self.dir / "transcript.md").write_text("\n".join(lines), encoding="utf-8")

    # ---- context assembly
    def recent_turns(self) -> list:
        return self.state.turns[self.state.folded:]

    def render_recent(self) -> str:
        rt = self.recent_turns()
        if not rt:
            return "(no turns yet)"
        return "\n\n".join(f"[Turn {t['n']} - {t['speaker']} ({t.get('kind', 'argument')})]\n{t['text']}" + self.quote_note(t) for t in rt)

    @staticmethod
    def quote_note(t: dict) -> str:
        uq = t.get("unverified_quotes") or []
        ca = t.get("citation_audit") or []
        note = ""
        if uq:
            note += ("\n[HARNESS CHECK: these quotations in this turn do not appear in any source read so far, so they may be misquoted, "
                     "paraphrased, from an unread page, or invented. Verify or challenge before relying on them: "
                     + " | ".join(f'"{q[:160]}"' for q in uq[:4]) + "]")
        if ca:
            note += ("\n[HARNESS CITATION AUDIT (automatic, limited retrieval; verify with read_source find=...): "
                     + " | ".join(f"\"{c['claim'][:140]}\" -> {c['verdict']}: {c['note']}" for c in ca) + "]")
        return note

    def context_block(self) -> str:
        s = self.state
        return (
            f"# TOPIC\n{self.topic.question}\n\n"
            f"# LEDGER (kept by the neutral moderator)\n{render_ledger(s.ledger)}\n\n"
            f"# EARLIER DEBATE (compressed)\n{s.summary or '(nothing compressed yet)'}\n\n"
            f"# SOURCE REGISTER (shared; re-read any with read_source)\n{self.reg.listing()}\n\n"
            f"# RECENT TURNS (verbatim)\n{self.render_recent()}\n"
        )

    # ---- one debater turn (with tool loop)
    def debater_turn(self, who: str, task: str, kind: str, want_state: bool = True) -> dict:
        name = self.names[who]
        n = len(self.state.turns) + 1
        user = self.context_block() + f"\n# YOUR TASK (Turn {n}, you are {name})\n{task}\n"
        if want_state:
            user += "\n" + self.ov.get("state", STATE_FORMAT)
        messages = [
            {"role": "system", "content": system_prompt(name, self.positions[who], self.ov.get("rules", SHARED_RULES))},
            {"role": "user", "content": user},
        ]
        used = []
        drafts = []      # prose the model wrote in the same message as a tool call
        final, finish = None, None
        for i in range(MAX_TOOL_ROUNDS + 1):
            use_tools = i < MAX_TOOL_ROUNDS
            if i == MAX_TOOL_ROUNDS:
                messages.append({"role": "user", "content": "Your research budget for this turn is used up. Do not call any more tools. "
                                 "Write your answer now in plain text, in the required format."})
            msg, finish = self.llm.chat(messages, role=f"{who}:{name}", tools=sources.TOOL_SCHEMAS if use_tools else None,
                                         meta={"turn": n, "kind": kind, "iter": i})
            calls = msg.get("tool_calls") or []
            if not calls:
                final = strip_think(msg.get("content"))
                if len(final) >= 80:
                    break
                final = None
                if not use_tools:
                    break
                continue
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            drafts.append(strip_think(msg.get("content")))
            for c in calls:
                fn = c["function"]["name"]
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                if fn == "search_sources":
                    out = self.tools.search(str(args.get("source") or "wikipedia"), str(args.get("query", "")))
                    used.append(f"search {args.get('source') or 'wikipedia'}: {args.get('query')}")
                elif fn == "read_source":
                    out = self.tools.read(str(args.get("ref", "")), args.get("offset", 0), str(args.get("find") or ""))
                    used.append(f"read {args.get('ref')}" + (f"@{args.get('offset')}" if args.get("offset") else "")
                                + (f" find='{args.get('find')}'" if args.get("find") else ""))
                else:
                    out = f"Unknown tool {fn}"
                if i == MAX_TOOL_ROUNDS - 1:
                    out += "\n\n[This was your last research round. Next you must write your answer.]"
                messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                with self.llm.log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"role": "tool-result", "turn": n, "tool": fn, "args": args, "result_head": out[:400]}, ensure_ascii=False) + "\n")
        for attempt in range(2):
            if final:
                break
            # Still nothing usable: ask once more, without reasoning, plain text only.
            messages.append({"role": "user", "content": "Write your final answer for this turn now. Plain text only, no tool calls, in the required format."})
            msg, finish = self.llm.chat(messages, role=f"{who}:{name}:forced", thinking=False,
                                         meta={"turn": n, "kind": kind, "iter": f"forced{attempt}"})
            final = strip_think(msg.get("content"))
        final = recover_draft(final or "(no answer produced)", drafts)
        body, st = parse_state_block(final) if want_state else (final, {})
        turn = {"n": n, "speaker": f"{who}:{name}", "who": who, "text": body, "state": st, "tools": used, "kind": kind,
                "unverified_quotes": unverified_quotes(body, self.reg)}
        if turn["unverified_quotes"]:
            print(f"  harness: {len(turn['unverified_quotes'])} quotation(s) not found in any source read", flush=True)
        if kind == "argument":
            try:
                turn["citation_audit"] = self.audit_citations(body, n)
            except Exception as e:  # the audit is advisory; never let it break the debate
                print(f"  citation audit failed: {e}", flush=True)
        self.state.turns.append(turn)
        self.save()
        print(f"  Turn {n} {name}: {len(body.split())} words, convergence={st.get('conv')}", flush=True)
        return turn

    # ---- automatic citation audit (advisory)
    def audit_citations(self, text: str, n: int) -> list:
        """Check [S#]-cited sentences against the cited source: quotations are looked up in the whole document first."""
        def words(x):
            return set(re.findall(r"[a-z]{4,}", x.lower()))

        items = []
        for sent in quotes.sentences(text):
            ids = [f"S{i}" for i in re.findall(r"S(\d+)", " ".join(re.findall(r"\[(S\d+[^\]]*)\]", sent)))]
            ids = [i for i in dict.fromkeys(ids) if i in self.reg.items]
            if ids and len(sent) > 50:
                items.append((sent, ids))
        items = sorted(items, key=lambda x: (not quotes.quoted_spans(x[0], 3), -len(x[0])))[:6]   # quoting sentences first
        if not items:
            return []
        blocks, checks = [], []
        for k, (sent, ids) in enumerate(items, 1):
            passages, lines = [], []
            for q in quotes.quoted_spans(sent, 3)[:4]:
                for sid in ids + [i for i in self.reg.items if i not in ids]:
                    src = self.reg.text(sid)
                    hit = quotes.find(q, src)
                    if hit:
                        where = f"found verbatim in {sid}" + ("" if sid in ids else f" (NOT in the cited {', '.join(ids)})")
                        lines.append(f'"{q[:80]}" {where}')
                        passages.append(f"({sid}) ...{src[max(0, hit[0] - 400): min(hit[1], hit[0] + 900) + 400]}...")
                        break
                else:
                    lines.append(f'"{q[:80]}" NOT found in any source read')
            if not passages:          # nothing quoted or nothing located: fall back to the best-matching windows
                sw = words(sent)
                for sid in ids[:2]:
                    src = self.reg.text(sid)
                    wins = [(len(sw & words(src[i: i + 800])), i) for i in range(0, max(1, len(src)), 500)]
                    passages += [f"({sid}) ...{src[i: i + 800]}..." for _, i in sorted(wins, reverse=True)[:3]]
            checks.append(lines)
            blocks.append(f"CLAIM {k}: {sent}\n" + ("QUOTE CHECK (exact search of the whole document): " + "; ".join(lines) + "\n" if lines else "")
                          + "PASSAGES:\n" + "\n".join(passages))
        prompt = ("Check each CLAIM against the PASSAGES retrieved from the cited source. The retrieval is automatic and may miss the right "
                  "part of a long page, so use verdict \"not-found\" (not \"wrong\") if the passages do not show the claim. The QUOTE CHECK "
                  "lines are exact and authoritative about wording: do not report a found quotation as missing; judge whether the "
                  "passage supports what the claim uses it for.\n\n"
                  + "\n\n".join(blocks) +
                  '\n\nReturn ONLY JSON: {"results": [{"claim": <number>, "verdict": "supported"|"partly"|"not-found", "note": "<=25 words: what differs"}]}')
        msg, _ = self.llm.chat([{"role": "system", "content": MODERATOR_SYSTEM}, {"role": "user", "content": prompt}],
                               role="audit", thinking=False, max_tokens=1500, meta={"turn": n})
        data = extract_json(msg.get("content") or "")
        out = []
        for r in data.get("results", []):
            k = int(r.get("claim", 0)) - 1
            if 0 <= k < len(items) and r.get("verdict") != "supported":
                note = r.get("note", "") + (" | quote check: " + "; ".join(checks[k]) if checks[k] else "")
                out.append({"claim": items[k][0][:220], "verdict": r.get("verdict"), "note": note})
        print(f"  citation audit: {len(items)} checked, {len(out)} flagged", flush=True)
        return out

    # ---- moderator: ledger update + convergence
    def moderate(self, last_n: int = 2) -> dict:
        s = self.state
        new = s.turns[-last_n:]
        prompt = (
            f"Topic: {self.topic.question}\nA = {self.topic.a_name}, B = {self.topic.b_name}.\n\n"
            f"Previous ledger:\n{json.dumps(s.ledger, ensure_ascii=False)}\n\n"
            f"Earlier debate summary:\n{s.summary or '(none)'}\n\n"
            "Newest turns:\n" + "\n\n".join(f"[Turn {t['n']} - {t['speaker']}]\n{t['text']}" + self.quote_note(t) for t in new) +
            "\n\nUpdate the record. Return ONLY a JSON object with these keys:\n"
            '  "agreed": list of points both sides now accept (max 12, each <= 30 words),\n'
            '  "disputed": list of live disagreements (max 8, each <= 30 words),\n'
            '  "open_questions": list of factual questions that sources could settle (max 5),\n'
            '  "concessions": list of {"by": "A"|"B", "what": str, "grounds": "evidence"|"argument"|"politeness/none"} (cumulative, max 12),\n'
            '  "convergence": integer 0-10 (10 = both could sign one joint statement now),\n'
            '  "quality_note": one sentence on the debate quality (repetition, unsupported claims, sycophancy, fabricated sources),\n'
            '  "unsupported_claims": list of claims you suspect are invented or unsourced (may be empty).\n'
            "Rules for you: (1) Be strict: a concession with grounds 'politeness/none' must not count towards agreed points or convergence. "
            "(2) Every item in \"agreed\" must end with a tag: [S#] if a source read by the debaters supports it, or (reasoning only) if it rests "
            "on argument alone. A debater's own speculation (e.g. 'X probably builds on Y') must NOT be promoted to agreed as a fact. "
            "(3) Read the HARNESS CHECK / CITATION AUDIT notes: a claim flagged there is unsupported until a debater re-verifies it with the "
            "source; list such claims in unsupported_claims, and treat a concession made because of an unverified or flagged claim as "
            "'argument' at best. (4) Be sceptical when a debater says 'verified' - check that the verification is visible in the text. "
            "(5) If a concession dissolves the central distinction of the debate (for example by calling two rival explanations 'the same claim "
            "under different labels'), say so in quality_note. (6) Do not praise the debate as high quality unless you found no problems."
        )
        prompt += self.ov.get("moderator", "")
        data = None
        for attempt in range(2):
            msg, _ = self.llm.chat([{"role": "system", "content": MODERATOR_SYSTEM}, {"role": "user", "content": prompt}],
                                   role="moderator", thinking=(attempt == 0), max_tokens=14000 if attempt == 0 else 5000,
                                   meta={"round": s.round, "attempt": attempt})
            try:
                data = extract_json(msg.get("content") or "")
                break
            except Exception:
                prompt += "\n\nYour previous reply was not valid JSON. Return ONLY the JSON object."
        if data is None:
            print("  moderator: could not parse JSON; keeping old ledger", flush=True)
            return {"convergence": (s.ledger or {}).get("convergence", 0)}
        s.ledger = data
        s.mod_history.append({"round": s.round, "convergence": data.get("convergence"), "note": data.get("quality_note"),
                              "unsupported": data.get("unsupported_claims")})
        self.save()
        print(f"  moderator: convergence={data.get('convergence')} | {data.get('quality_note')}", flush=True)
        return data

    # ---- compression
    def compress(self):
        s = self.state
        excess = len(s.turns) - s.folded - VERBATIM_TURNS
        if excess <= 0:
            return
        old = s.turns[s.folded: s.folded + excess]
        prompt = (
            f"Topic: {self.topic.question}\n\nCurrent summary of the debate so far:\n{s.summary or '(none)'}\n\n"
            "Turns to fold into the summary:\n" +
            "\n\n".join(f"[Turn {t['n']} - {t['speaker']}]\n{t['text']}" + self.quote_note(t) for t in old) +
            "\n\nWrite the updated summary (max 600 words). Keep: each side's main arguments and the evidence they relied on "
            "(KEEP the [S#] source ids and what each source was used to show), concessions and the reasons for them, and how the "
            "positions have moved. Drop: rhetoric, repetition, pleasantries. Neutral voice, plain prose, no headings. "
            "IMPORTANT: do not turn a debater's assertion into established fact. Attribute it ('A claimed ...'), and mark any claim "
            "flagged in a HARNESS CHECK or CITATION AUDIT note, or that the other side disputed, as '(unverified)' or '(disputed)'."
        )
        msg, _ = self.llm.chat([{"role": "system", "content": MODERATOR_SYSTEM}, {"role": "user", "content": prompt}],
                               role="summarizer", thinking=False, max_tokens=2000, meta={"folded_turns": [t["n"] for t in old]})
        text = strip_think(msg.get("content"))
        if text:
            s.summary = text
            s.folded += excess
            self.save()
            print(f"  compressed turns {old[0]['n']}-{old[-1]['n']} into summary ({len(text.split())} words)", flush=True)

    # ---- closing phase: joint statement
    def closing(self) -> bool:
        s = self.state
        s.closing_attempts += 1
        print(f"== closing attempt {s.closing_attempts}", flush=True)
        order = ["A", "B"] if s.closing_attempts % 2 else ["B", "A"]
        draft = None
        speaker = order[0]
        for step in range(4):
            if step == 0:
                task = ("The moderator judges that your positions have come close. Draft a JOINT STATEMENT (max 300 words) that "
                        "states (1) what you both accept, (2) which mechanism or account explains what, (3) any residual "
                        "disagreement, honestly. Write it so that the other debater can endorse it. Begin your reply with 'JOINT DRAFT:'.")
            else:
                task = (f"The other debater proposed this joint statement:\n\n{draft}\n\nReply in exactly this format:\n"
                        "CHECK: (a) the strongest objection from your starting position that this statement does NOT address; "
                        "(b) go through every factual sentence of the draft and say whether the sources you have read support it "
                        "(re-read with read_source find=... if unsure); flag any that overstate the evidence or attribute something to the wrong source.\n"
                        "VERDICT: ENDORSE or REVISE  (ENDORSE only if you could sign the statement exactly as written, with no unaddressed "
                        "objection that you consider important and no unsupported factual sentence)\n"
                        "STATEMENT: (only if REVISE) the complete revised statement, max 300 words.")
            if self.ov:
                task = self.ov["draft"] if step == 0 else self.ov["review"].replace("{draft}", draft)
            t = self.debater_turn(speaker, task, kind="closing", want_state=False)
            text = t["text"]
            verdict = re.findall(r"VERDICT:\s*\**\s*(ENDORSE|REVISE)", text, re.I)
            if step > 0 and verdict and verdict[-1].upper() == "ENDORSE":
                s.agreed, s.joint_statement = True, draft
                self.save()
                print("  joint statement ENDORSED", flush=True)
                return True
            if step > 0:
                m = re.search(r"STATEMENT:\s*(.*)$", text, re.S | re.I)
                draft = m.group(1).strip() if m and len(m.group(1)) > 80 else draft
            else:
                draft = re.sub(r"^\W*JOINT DRAFT\s*:?\s*", "", text, flags=re.I)
            speaker = "B" if speaker == "A" else "A"
        self.save()
        return False

    # ---- main loop
    def half_round(self) -> bool:
        t = self.state.turns
        return bool(t) and t[-1].get("kind") == "argument" and t[-1].get("who") == "A"

    def run(self):
        s = self.state
        print(f"Debate: {self.topic.question[:100]}...\nrun dir: {self.dir}", flush=True)
        while s.round < self.max_rounds and not s.agreed:
            half = self.half_round()      # resumed between A's turn and B's reply
            if not half:
                s.round += 1
            print(f"== round {s.round}", flush=True)
            for who in (("B",) if half else ("A", "B")):
                if s.round == 1 and who == "A":
                    task = ("Give your opening statement. First research: search, then READ (read_source) at least two articles in full "
                            "that are relevant to your side; use exact URLs from the search results. Do not argue before you have read. Then state your position, your two or three strongest arguments with "
                            "evidence, and what evidence would make you change your mind.")
                elif s.round == 1 and who == "B":
                    task = ("Give your opening statement and respond to the other debater's opening. Research first: read (read_source) the sources "
                            "the other debater cited, to check them, and at least two further articles for your own side. State your position, your two or three strongest "
                            "arguments with evidence, and what evidence would make you change your mind.")
                else:
                    task = ("Reply to the other debater's last turn and advance the debate. Research whatever your argument needs, "
                            "especially anything the other side cited or quoted that you haven't verified (read_source with find=... jumps to a "
                            "passage; heed any HARNESS CHECK notes). Before you concede anything, first work out the strongest reply that a "
                            "leading specialist of your starting position would make to the other debater's last turn, and concede only what "
                            "survives that test. Every concession must say which source passage [S#] or which argument forces it, and you must "
                            "not concede the central distinction of the debate itself (for example by declaring the two rival accounts to be the "
                            "same claim under different labels) unless you can show it. If a point of the ledger is now settled, move on to what "
                            "is still disputed. Also look for lines of evidence neither side has used yet.")
                task = self.ov.get("opening_a" if (s.round, who) == (1, "A") else "opening_b" if s.round == 1 else "reply", task)
                if self.topic.hints.get(who):
                    task += f"\nLines of research you may find useful (optional, verify before relying on them): {self.topic.hints[who]}"
                self.debater_turn(who, task, kind="argument")
            mod = self.moderate()
            self.compress()
            mc = mod.get("convergence") or 0
            last = [t["state"] for t in s.turns[-2:] if t.get("state")]
            selfc = [x.get("conv") or 0 for x in last]
            propose = any(x.get("propose") for x in last)
            prev_mc = s.mod_history[-2]["convergence"] if len(s.mod_history) >= 2 else 0
            sustained = mc >= 8 and (prev_mc or 0) >= 8          # two consecutive high moderator scores
            if s.round >= MIN_ROUNDS_BEFORE_CLOSING and s.closing_attempts < 3 and sustained and selfc and min(selfc) >= 7 and propose:
                if self.closing():
                    break
                self.compress()
        # Out of rounds but close: make one last attempt at a joint statement before settling for final positions.
        last_mc = (s.mod_history[-1]["convergence"] or 0) if s.mod_history else 0
        if not s.agreed and last_mc >= 7 and s.closing_attempts < 3 and s.round >= self.max_rounds:
            self.closing()
        if not s.agreed or self.ov:   # crux mode always ends with each side's list of required premises
            self.final_positions()
        self.final_report()

    def final_positions(self):
        print("== final positions", flush=True)
        for who in ("A", "B"):
            self.debater_turn(who, self.ov.get("final") or "The debate is ending without a joint statement. State your final position in 200 words: what you now "
                                    "accept from the other side, what you still reject and why, and what evidence would settle it.",
                              kind="final", want_state=False)

    def final_report(self):
        s = self.state
        prompt = (
            f"Topic: {self.topic.question}\nA = {self.topic.a_name}: {self.topic.a_position}\nB = {self.topic.b_name}: {self.topic.b_position}\n\n"
            f"Outcome: {'JOINT STATEMENT ENDORSED BY BOTH' if s.agreed else 'no joint statement endorsed'}\n"
            f"Joint statement:\n{s.joint_statement or '(none)'}\n\nFinal ledger:\n{render_ledger(s.ledger)}\n\n"
            f"Compressed history:\n{s.summary}\n\nLast turns:\n{self.render_recent()}\n\n"
            f"Sources read:\n{self.reg.listing()}\n\nModerator notes per round:\n{json.dumps(s.mod_history, ensure_ascii=False)}\n\n"
            + (self.ov.get("report") or "Write a final report in English (max 700 words, markdown): 1) outcome in two sentences; 2) what was agreed; 3) what remains "
            "disputed; 4) how each side's position moved and what moved it; 5) the strongest evidence used, with source ids; "
            "6) an honest assessment of the debate's quality (repetition, unsupported claims, sycophancy, tool use) and the key "
            "unresolved empirical questions.")
        )
        msg, _ = self.llm.chat([{"role": "system", "content": MODERATOR_SYSTEM}, {"role": "user", "content": prompt}],
                               role="final-report", thinking=True, max_tokens=14000)
        (self.dir / "final.md").write_text(f"# Final report\n\n{strip_think(msg.get('content'))}\n", encoding="utf-8")
        print("== done. see final.md", flush=True)


# ------------------------------------------------------------------ CLI

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic")
    ap.add_argument("--rounds", type=int, default=8)
    ap.add_argument("--no-thinking", action="store_true", help="disable model reasoning (fast smoke tests only)")
    ap.add_argument("--resume")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    if args.resume:
        run_dir = Path(args.resume)
        topic = Topic(**json.loads((run_dir / "topic.json").read_text(encoding="utf-8")))
    else:
        topic = Topic(**json.loads(Path(args.topic).read_text(encoding="utf-8")))
        run_dir = HERE / "runs" / f"{datetime.now():%Y%m%d-%H%M%S}-{topic.slug}{('-' + args.tag) if args.tag else ''}"
        run_dir.mkdir(parents=True)
        (run_dir / "topic.json").write_text(json.dumps(topic.__dict__, indent=2), encoding="utf-8")
    llm = LLM(run_dir / "log.jsonl", thinking=not args.no_thinking)
    d = Debate(topic, run_dir, llm, args.rounds)
    if args.resume:
        d.load()
        h = d.state.mod_history
        if d.state.turns and not d.half_round() and (not h or h[-1]["round"] < d.state.round):   # catch the ledger up after an interrupted/failed moderation
            d.moderate(last_n=4)
            d.compress()
    d.run()


if __name__ == "__main__":
    main()
