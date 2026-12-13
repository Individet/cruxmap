# Lab report 002: Marxist vs. Objectivist (2026-12-13)

First full run in `crux` mode: find the premises that separate the two, not an agreement.
Model: Qwen4-35B-A3B on both sides and as moderator. 8 rounds, 15 sources read.

**Outcome: no signed map.** The moderator's final score for how complete and fair the map was: 6 of 10 (7 needed to attempt one).
Each side did write the list of premises one would have to accept to join it.

*This report summarises what the debaters and moderator wrote. It has not been independently fact-checked, and the positions
below are the model's renderings of Marx and Rand, not authoritative statements of either.*

## Where they ended up, in plain words
1. **What comes first, the individual or the relations?** The Objectivist: a thing must be what it is before it can stand in any
   relation. The Marxist: some relations are part of what makes a thing what it is, a person included.
2. **Who is anything good or bad for?** The Objectivist: only an individual living being, so if a person's essence lies in social
   relations, there is nobody for capitalism to wrong. The Marxist named this as their own weakest point.
3. **Is there a fixed human nature?** Reason as something each person must exercise, versus a nature that takes its form from how
   people produce in a given period.
4. **Is anything taken from the worker if no force is used?** It depends on whether ownership comes before social arrangements or
   is created by them.

Both accepted that exploitation in Marx's sense involves no fraud, so pointing to consent at the point of sale does not settle it.

## What the run did well
- Each side learned to state the other's premise in terms the other accepted.
- Early strawmen (Rand "making value depend on demand"; a socialised Robinson Crusoe) were dropped after checking or challenge.

## What it did badly
- **Citations.** Debaters declared quotations verbatim against the harness audit without showing the passage. The audit only
  searches a few chunks of long pages, so which side was right is unknown in several cases.
- **Too metaphysical.** The economics was dropped: whether value *is* social labour was never tested. Nor was how Rand justifies
  first ownership of unowned things. The moderator raised both as missed.
- **Jargon.** The final texts are hard to read for anyone who did not follow the whole exchange.

## Harness bug found during the run
Argument text written alongside a tool call was dropped. Turns 2 and 7 were restored from the logs before the debate went on,
and the harness is fixed.

## Next
- Audit that locates the exact quotation in the full page instead of sampling chunks.
- Ask each side to cover economics and history before the map is drafted.
- A plain-language summary as a required output.
- Single-model baseline (see report 001).
