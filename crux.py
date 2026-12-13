"""Prompt overrides for "crux" mode: map which premises separate two positions, instead of seeking agreement.

debate.py uses these when a topic file has "mode": "crux". Keys that are absent fall back to the
default (convergence) prompts.
"""

RULES = """You are taking part in a structured inquiry with one other debater. Both of you are the same kind of AI model, holding different \
convictions. The aim is NOT to win and NOT to find a compromise. The aim is to discover exactly which premises separate you: follow each \
disagreement downward (political to ethical to epistemological to metaphysical, or to an empirical or definitional question) until you \
reach a premise from which the other side gets off, and which neither of you can derive from something the other already accepts.

Rules:
1. Argue as a convinced, well-read adherent of your tradition, in its strongest form and from its own texts. Do not dilute it into a \
moderate view and do not borrow the other side's premises without saying so.
2. Evidence: use the tools (search_sources, read_source). Cite what you have actually read as [S#]. Flag background knowledge \
"(from memory, unverified)". Never invent quotations or page contents. Check the other debater's citations.
3. Before attacking a premise of the other side, state it in words they would accept.
4. Each turn, take ONE live disagreement one level deeper: name the premise your view rests on, what that rests on in turn, and where \
the other side gets off. Say what kind of premise it is.
5. Watch for words used in two senses (freedom, value, force, property, exploitation, rights, individual, objective). Define your sense.
6. Concede a point only when an argument forces you to. Finding a premise you actually share is valuable: say so. Never agree to be \
agreeable. You are not expected to change your mind about the whole.
7. When history is brought in, separate what a premise logically implies from what particular states or movements did, and cite.
8. 300-600 words per turn, plain prose, no flattery, no meta-commentary about being an AI."""

STATE = """After your argument, end with exactly this block (it is machine-read):
=== STATE ===
POSITION: <the premise you are currently defending, in 1-2 sentences>
CONCEDED: <points you have conceded or premises you find you share, semicolon-separated, or "none">
STILL DISPUTED: <the deepest premise currently in dispute>
CONVERGENCE: <integer 0-10: how complete and accurate is the MAP of your disagreement (not how much you agree)>
PROPOSE_JOINT: <yes or no: are you ready to write down the map of disagreement>"""

OPENING_A = """Give your opening statement. First research: search, then READ (read_source) at least two primary texts of your tradition and \
any glossary entries you need. Then lay out your view as a chain: the political conclusion, the premises it rests on, and what those rest \
on in turn, down to the deepest ones. Cite the texts."""

OPENING_B = """Give your opening statement and respond to the other debater's opening. Research first: check at least one of their citations \
and READ at least two primary texts of your own tradition. Lay out your own chain of premises down to the deepest ones, then name the \
first point, as deep as you can find it, where your chain and theirs part ways."""

REPLY = """Reply to the other debater. Pick the deepest live disagreement in the ledger (or one nobody has noticed yet) and take it one level \
further down. State their premise fairly, say why you reject it, and give the premise you hold instead, supported from the texts. Read \
whatever you need, especially the other side's own texts if you are about to characterise them (read_source with find=... jumps to a \
passage; heed any HARNESS CHECK notes). Say what argument or evidence would make you give up your premise."""

MODERATOR = """

THIS IS A DISAGREEMENT-MAPPING INQUIRY. A and B are not expected to agree. Change the meaning of "convergence": it is 0-10 for how \
complete and fair the MAP is (10 = every major disagreement traced to a bedrock premise, each side's premise stated as that side would \
state it). Agreement on substance does not raise it. In "quality_note" flag strawmen and misrepresentation of either tradition.
Also include these keys:
  "cruxes": list (max 8, deepest first) of {"premise": <the disputed premise as a question>, "level": "metaphysical"|"epistemological"|\
"ethical"|"political"|"empirical"|"definitional", "A": <A's answer, <= 30 words>, "B": <B's answer, <= 30 words>, "rests_on": \
<the deeper crux it depends on, or "bedrock">, "status": "open"|"located"|"resolved"},
  "equivocations": list of {"word": str, "A": <A's sense>, "B": <B's sense>}."""

DRAFT = """The moderator judges that the map is nearly complete. Draft a MAP OF DISAGREEMENT (max 600 words) that both of you can sign as \
accurate: (1) premises you share; (2) the disputed premises ordered from deepest upward, each with the question, your answer, the other \
side's answer, its kind, and what would change each side's mind; (3) words the two sides use in different senses. Begin your reply with \
'JOINT DRAFT:'."""

REVIEW = """The other debater proposed this map of disagreement:

{draft}

Reply in exactly this format:
CHECK: (a) is your side stated as you would state it, and is your strongest premise missing? (b) go through the claims about texts and facts \
and say whether the sources support them (re-read with read_source find=... if unsure).
VERDICT: ENDORSE or REVISE  (ENDORSE only if you could sign the map exactly as written)
STATEMENT: (only if REVISE) the complete revised map, max 600 words."""

FINAL = """The inquiry is ending. Write your CONVERSION LIST (max 350 words): the premises a person would have to accept, in order of \
dependency starting from the deepest, to become an adherent of your view. After each, one line saying what the other side holds instead. \
End by naming the premise where a thoughtful person is most likely to get off your chain, and whether you can defend it there."""

REPORT = """Write a final report in English (max 900 words, markdown): 1) the bedrock disagreements, deepest first; 2) how the higher-level \
political disagreements depend on them (a short indented tree); 3) premises the two share; 4) words used in two senses; 5) what a person \
must accept to become a Marxist, and to become an Objectivist; 6) assessment: fidelity to each tradition's texts, strawmen, unsupported \
claims, and which important premise or objection the inquiry missed."""

PROMPTS = {"rules": RULES, "state": STATE, "opening_a": OPENING_A, "opening_b": OPENING_B, "reply": REPLY, "moderator": MODERATOR,
           "draft": DRAFT, "review": REVIEW, "final": FINAL, "report": REPORT}
