# Lab report 003: debate vs. one agent on the same budget (2026-12-13)

Question: is Qwen4-35B-A3B just as good without debating, given the same number of output tokens?

## Setup
- Task: the Marxist vs. Objectivist map from report 002.
- **Debate:** the finished run (two debaters and a moderator), 193,851 output tokens.
- **Single agent:** one Qwen mapping both sides alone, 21 revisions with the same tools, 194,453 output tokens.
- **Single agent, first draft:** its first turn only, a few percent of the budget.
- All three were turned into a final text with one identical prompt.
- Two Claude Opus judges graded them blind, under different letter assignments, checking quotations against each text's own sources.

## Result (sum of seven scores, each 1-10)

| | judge 1 | judge 2 | mean |
|---|---|---|---|
| Single agent, full budget | 49 | 47 | 48 |
| Single agent, first draft | 37 | 42 | 39.5 |
| Debate | 32 | 33 | 32.5 |

Both judges ranked the full single agent first and the debate at or near the bottom. The largest gaps were in clarity
(debate 3 of 10, single agent 7) and citation accuracy (debate 5, single agent 8-9).

On this task, debating did not help. The same tokens spent by one agent gave a clearly better map.

## Why this is weaker evidence than it looks
- **One topic, one run of each.** It cannot show that debate is worse in general.
- **The single agent had the fixed citation checker**; the debate ran with the old one. This probably inflates the citation gap.
- **Input was not matched:** the single agent read 1.6M prompt tokens against the debate's 0.9M.
- **The debate's budget was split:** about 91,000 of its output tokens went to the moderator.
- **The final text was written from different material:** the debate's from its ledger, summary and last turns, the single
  agent's from its own draft. Compression may explain part of the debate's jargon and lost precision.
- The judges are language models, and all three texts broke the 900-word limit.

## Second debate, with the fixed citation checker
The debate was run again on the same topic with the new checker (and the dropped-text fixes from report 002): 8 rounds,
219,373 output tokens, so about 13% more than the single agent had. No signed map this time either.

Two new Opus judges graded all four texts together, blind, under different letter assignments:

| | judge 3 | judge 4 | mean | citation accuracy (1-10) |
|---|---|---|---|---|
| Single agent, full budget | 53 | 52 | 52.5 | 9, 9 |
| Single agent, first draft | 47 | 42 | 44.5 | 7, 6 |
| Debate, new checker | 33 | 38 | 35.5 | 7, 9 |
| Debate, old checker | 32 | 37 | 34.5 | 7, 6 |

Scores are only comparable within one batch of judges, so do not compare these with the first table.

- The new checker helped quotations: both judges found every quotation they checked in the new debate's text verbatim.
- It did not close the gap. Overall the two debates are about equal, and both are well behind the single agent.
- Both judges named the same worst error in the new debate: it lists among **shared** premises that hunger can make a
  formally free contract coercive, and has the Objectivist grant this. Rand rejects it. The debater playing the Objectivist
  conceded something its own side would not, the same yielding seen in report 001.

This removes the citation checker as the explanation. The other limits above still apply.

## Next
A puzzle benchmark with answers computed by brute force (`bench.py`) compares debate with majority voting and
self-revision on equal tokens. It needs no judge. Results will be added here.
