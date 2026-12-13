"""Offline flow test: fake model, exercises tools, compression, moderation, closing, final report."""
import json, os, sys, tempfile
from pathlib import Path
os.environ["DEBATE_VERBATIM"] = "2"
import debate
debate.MIN_ROUNDS_BEFORE_CLOSING = 2

STATE = "\n=== STATE ===\nPOSITION: p\nCONCEDED: none\nSTILL DISPUTED: x\nCONVERGENCE: {c}\nPROPOSE_JOINT: {p}"

class Fake(debate.LLM):
    def __init__(self, d):
        super().__init__(d / "log.jsonl"); self.n = 0; self.closing = 0
    def chat(self, messages, role, tools=None, thinking=None, max_tokens=None, meta=None):
        self.n += 1
        last = [m for m in messages if m["role"] == "user"][0]["content"].split("# YOUR TASK")[-1]
        if role == "moderator":
            return {"content": json.dumps({"agreed": ["a"], "disputed": ["d"], "open_questions": [], "concessions": [], "convergence": 9,
                                           "quality_note": "ok", "unsupported_claims": [],
                                           "cruxes": [{"premise": "q?", "level": "ethical", "status": "open", "A": "x", "B": "y", "rests_on": "bedrock"}],
                                           "equivocations": [{"word": "freedom", "A": "x", "B": "y"}]})}, "stop"
        if role == "audit":
            return {"content": json.dumps({"results": [{"claim": 1, "verdict": "not-found", "note": "test"}]})}, "stop"
        if role == "summarizer":
            return {"content": "SUMMARY of old turns [S1]."}, "stop"
        if role == "final-report":
            return {"content": "REPORT"}, "stop"
        if tools and not any(m["role"] == "tool" for m in messages):
            return {"content": "", "tool_calls": [{"id": "1", "function": {"name": "search_sources", "arguments": json.dumps({"query": "Carl Jung"})}}]}, "tool_calls"
        if "JOINT DRAFT" in last:
            return {"content": "JOINT DRAFT: we agree on X " + "word " * 30}, "stop"
        if "proposed this" in last:
            self.closing += 1
            return {"content": ("CHECK: ok\nVERDICT: ENDORSE" if self.closing >= 2 else "CHECK: no\nVERDICT: REVISE\nSTATEMENT: changed " + "word " * 30)}, "stop"
        return {"content": "Argument text with a claim about sources that is long enough to audit [S1]. " + "word " * 100 + STATE.format(c=8, p="yes")}, "stop"

d = Path(tempfile.mkdtemp()); (d / "topic.json").write_text("{}")
t = debate.Topic(**json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "topics/archetypes.json").read_text()))
deb = debate.Debate(t, d, Fake(d), 4)
deb.run()
s = deb.state
print("turns", len(s.turns), "folded", s.folded, "agreed", s.agreed, "closing_attempts", s.closing_attempts)
print("summary:", s.summary); print((d / "final.md").read_text()[:80])
assert s.agreed
print("tools used in turn1:", s.turns[0]["tools"])
print("FLOW OK")
