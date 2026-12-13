# Lab report 001: archetypes vs. diffusion (2026-12-12)

## Question under study
Can a single small local model (Qwen4-35B-A3B, Q4, llama.cpp, 8 GB VRAM + CPU offload) reason better about a hard question
when two instances of it argue opposite sides?

This report does **not** answer that: there is no single-model baseline yet. It records what the debates did.

## Topic
Are cross-cultural similarities in myth explained by archetypes latent in the psyche (A) or by shared origin and transmission (B)?

## Runs

| run | harness | rounds | outcome | sources read |
|---|---|---|---|---|
| 2 | first full version | 4 | joint statement endorsed | 6 |
| 3 | hardened (audit, quote check, stricter closing, side hints, OpenAlex) | 10 | no joint statement; shared partition and stated residue | 25 |

Run 1 was stopped after one turn (the debater guessed URLs instead of reading search results, and conceded in its opening).

## Findings
1. **Early agreement was largely yielding.** An independent audit of run 2 by a larger model found that side A gave way partly in
   response to invented or misattributed details, which both debaters then repeated. The moderator promoted one debater's
   speculation to "agreed".
2. **Verification helps the moderator more than the debaters.** In run 3 the moderator used the quote check and citation audit to
   hold its convergence score below the debaters' own scores. Debaters still declared quotes "verbatim" on self-report.
3. **Run 3 ended somewhere useful.** Both sides accepted that shared cognition constrains what is transmitted and that
   transmission explains distribution and surface similarity. They did not agree whether the cognitive remainder is a rival
   explanation. Both endorsed a test: a dated tradition in two populations with no possible genealogical link.
4. **Late rounds repeat.** Little new information after roughly round 7.

## Limits
- Found on 2026-12-13: the harness dropped argument text that a debater wrote in the same message as a tool call. In run 3,
  turns 9 and 13 (of 22) appear to be affected, so the other side and the moderator saw a shortened argument. Fixed since.
- One topic, one run per configuration, same speaking order both times.
- Run 3 was not independently audited. The research hints given to each side were written by the harness author, so its
  improvement over run 2 cannot be attributed to the harness alone.
- Scholarly sources were mostly abstracts.
- The citation audit's flag rate was high and it is not known how many flags were real errors.

## Next
- Baseline: same model, same sources, similar token budget, one agent writing a for-and-against report; blind judging.
- Questions with known answers, to measure whether debate improves correctness at all.
