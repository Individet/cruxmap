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

## Puzzle benchmark (2026-12-14)
`bench.py` asks a different question with answers computed by brute force, so no judge is involved: 24 generated puzzles,
six each of knapsack, scheduling, tour and seating-count problems.

The "debate" here is simpler than above, with no moderator or sources: two independent answers, and while they differ each
solver sees the other's solution and answers again (at most twice). Voting and self-revision get at least as many output
tokens as the debate used on that puzzle.

| method | all 24 | the 10 where the first two answers differed | output tokens |
|---|---|---|---|
| One answer | 20/24 | 6/10 | 140,441 |
| Debate | 24/24 | 10/10 | 410,744 |
| Majority vote | 24/24 | 10/10 | 449,889 |
| Self-revision | 22/24 | 8/10 | 469,626 |

- **Debate and voting tied.** Neither solved a puzzle the other missed. On these puzzles the gain over one answer is
  explained just as well by extra independent attempts as by the two seeing each other's work.
- Debate solved two puzzles that self-revision missed (sign test p=0.50), and four that the single answer missed
  (p=0.12). With 24 puzzles neither difference is clear of chance.
- **The puzzles were too easy to separate the methods at the top:** debate and voting got everything right.
- Three of the single answer's four misses gave no answer at all, so part of what more tokens buys here is finishing within
  the 14,000-token limit per reply.

## Overall
On the open-ended map, debate did clearly worse than one agent with the same output budget (one topic). On puzzles it did
better than one answer, but no better than majority voting. Neither test shows a benefit from the debating itself.
