"""Single-agent baseline: the same question, tools, sources and output-token budget as a finished debate.

    python solo.py runs/<finished debate dir>

Writes runs/<...>-solo/ and, for blind comparison, three texts produced by one identical final prompt:
    compare/debate.md      from the debate's record
    compare/solo.md        from the solo agent's last draft
    compare/solo-first.md  from the solo agent's first draft (what a fraction of the budget buys)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import crux
import debate

RESERVE = 6000   # tokens kept for the final text

RULES = """You are a careful, well-read analyst working alone. Your task is to map exactly which premises separate two positions: \
follow each disagreement downward (political to ethical to epistemological to metaphysical, or to an empirical or definitional \
question) until you reach a premise from which one side gets off and which neither can derive from something the other accepts.

Rules:
1. State each side as a convinced, well-read adherent would, in its strongest form and from its own texts. Judge neither.
2. Use the tools (search_sources, read_source). Cite what you have actually read as [S#]. Flag background knowledge \
"(from memory, unverified)". Never invent quotations or page contents.
3. Watch for words used in two senses (freedom, value, force, property, exploitation, rights, individual, objective).
4. When history is brought in, separate what a premise logically implies from what particular states or movements did.
Plain prose, no flattery, no meta-commentary about being an AI."""

FIRST = """Research first: search, then READ (read_source) at least two primary texts of EACH tradition. Then write a MAP OF \
DISAGREEMENT (max 1200 words): premises both share; disputed premises ordered from deepest upward, each with the question, each \
side's answer and what would change its mind; words used in two senses; what a person must accept to join each side."""

REVISE = """Improve your map. Find its weakest part: a strawman, an unsupported or flagged claim, a premise not yet traced to bedrock, \
or an objection the best adherent of either side would raise that it misses. Research whatever you need (read_source find=... jumps \
to a passage). Then output the COMPLETE revised map (max 1200 words) and nothing else."""

DELIVERABLE = """Write the finished map for a reader who has seen nothing else (max 900 words, markdown): 1) the bedrock disagreements, \
deepest first; 2) how the higher-level political disagreements depend on them (a short indented tree); 3) premises the two sides \
share; 4) words used in two senses; 5) what a person must accept to become a Marxist, and to become an Objectivist. Keep the source \
ids. Call the sides "the Marxist" and "the Objectivist". Do not mention how the material was produced: no debaters, turns, \
moderator, drafts, concessions or audits."""


class Solo(debate.Debate):
    draft = ""

    def context_block(self) -> str:
        checks = self.quote_note(self.state.turns[-1]) if self.state.turns else ""
        return (f"# TOPIC\n{self.topic.question}\n\n# THE TWO POSITIONS\n{self.topic.a_name}: {self.topic.a_position}\n"
                f"{self.topic.b_name}: {self.topic.b_position}\n\n# SOURCE REGISTER (re-read any with read_source)\n{self.reg.listing()}\n\n"
                f"# YOUR CURRENT MAP\n{self.draft or '(none yet)'}{checks}\n")


def deliverable(llm: debate.LLM, topic, material: str, path: Path):
    msg, _ = llm.chat([{"role": "system", "content": debate.MODERATOR_SYSTEM},
                       {"role": "user", "content": f"Topic: {topic.question}\n\nMATERIAL:\n{material}\n\n{DELIVERABLE}"}],
                      role="deliverable", thinking=True, max_tokens=14000)
    path.write_text(debate.strip_think(msg.get("content")) + "\n", encoding="utf-8")
    print(f"  wrote {path}", flush=True)


def main():
    src = Path(sys.argv[1]).resolve()
    topic = debate.Topic(**json.loads((src / "topic.json").read_text(encoding="utf-8")))
    log = [json.loads(l) for l in (src / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    budget = sum(e.get("completion_tokens") or 0 for e in log)

    out = src.parent / (src.name + "-solo")
    cmp_dir = out / "compare"
    cmp_dir.mkdir(parents=True, exist_ok=True)
    llm = debate.LLM(out / "log.jsonl")
    d = Solo(topic, out, llm, 0)
    d.names = {"A": "Analyst"}
    d.positions = {"A": "none. You hold no side; you are mapping the disagreement."}
    d.ov = {"rules": RULES}
    if (out / "state.json").exists():          # resume
        d.load()
        d.draft = d.state.turns[-1]["text"] if d.state.turns else ""
        llm.used = sum(json.loads(l).get("completion_tokens") or 0 for l in llm.log_path.read_text(encoding="utf-8").splitlines())
    print(f"budget: {budget} output tokens (as used by the debate)", flush=True)

    while llm.used < budget - RESERVE:
        task = REVISE if d.state.turns else FIRST
        if not d.state.turns:
            task += f"\nPossible lines of research: {topic.a_hints} {topic.b_hints}"
        turn = d.debater_turn("A", task, kind="argument", want_state=False)
        if len(turn["text"]) > 1500:           # ignore a failed or truncated revision
            d.draft = turn["text"]
        print(f"  solo tokens used: {llm.used}/{budget}", flush=True)

    first = next(t["text"] for t in d.state.turns if len(t["text"]) > 1500)
    deliverable(llm, topic, d.draft, cmp_dir / "solo.md")

    # the two extra texts are outside the solo budget
    other = debate.LLM(out / "compare-log.jsonl")
    st = json.loads((src / "state.json").read_text(encoding="utf-8"))
    finals = "\n\n".join(f"[{t['speaker']}]\n{t['text']}" for t in st["turns"][-4:])
    deliverable(other, topic, f"{debate.render_ledger(st['ledger'])}\n\n{st['summary']}\n\n{finals}", cmp_dir / "debate.md")
    deliverable(other, topic, first, cmp_dir / "solo-first.md")
    print("== solo done", flush=True)


if __name__ == "__main__":
    assert crux.PROMPTS
    main()
