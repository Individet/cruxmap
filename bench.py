"""Does debating make the model solve more problems than using the same tokens alone?

Problems are generated and solved by brute force here, so scoring needs no judge.

Methods, per problem (all start from the same first answer):
  single  one answer
  debate  two independent answers; while they differ, each sees the other's solution and answers again (max 2 exchanges)
  vote    independent answers until the debate's token count is reached; majority wins
  revise  one agent rechecking its own answer until the debate's token count is reached

    python bench.py --pilot            # one problem of each kind, single answers only
    python bench.py --n 24             # resumable; results in runs/bench/results.jsonl
    python bench.py --report
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import re
from collections import Counter
from math import comb
from pathlib import Path

import debate

OUT = Path(__file__).parent / "runs" / "bench"
MAX_TOKENS = 14000
MAX_SAMPLES = 12


# ------------------------------------------------------------------ problems (each returns question, answer)

def knapsack(r: random.Random):
    n = 10
    items = [(r.randint(11, 60), r.randint(15, 90)) for _ in range(n)]
    cap = int(sum(w for w, _ in items) * 0.42)
    pairs = r.sample(list(itertools.combinations(range(n), 2)), 5)
    banned, needs = pairs[:3], pairs[3:]
    best = 0
    for mask in range(1 << n):
        has = [mask >> i & 1 for i in range(n)]
        if any(has[a] and has[b] for a, b in banned) or any(has[a] and not has[b] for a, b in needs):
            continue
        if sum(items[i][0] for i in range(n) if has[i]) <= cap:
            best = max(best, sum(items[i][1] for i in range(n) if has[i]))
    q = (f"Choose a subset of these items with total weight at most {cap}, maximising total value.\n"
         + "\n".join(f"item {i + 1}: weight {w}, value {v}" for i, (w, v) in enumerate(items))
         + "\nForbidden together: " + "; ".join(f"{a + 1} and {b + 1}" for a, b in banned)
         + "\nRequirements: " + "; ".join(f"if you take {a + 1} you must also take {b + 1}" for a, b in needs)
         + "\nWhat is the maximum total value?")
    return q, best


def schedule(r: random.Random):
    n = 12
    d = [r.randint(7, 49) for _ in range(n)]
    pairs = r.sample(list(itertools.combinations(range(n), 2)), 8)
    best = 10 ** 9
    for rest in itertools.product(range(3), repeat=n - 1):
        m = (0,) + rest
        if all(m[a] != m[b] for a, b in pairs):
            load = [0, 0, 0]
            for i in range(n):
                load[m[i]] += d[i]
            best = min(best, max(load))
    q = (f"{n} jobs must each be run on one of 3 identical machines. Durations: "
         + ", ".join(f"J{i + 1}={x}" for i, x in enumerate(d))
         + ". These pairs may NOT run on the same machine: " + "; ".join(f"J{a + 1} and J{b + 1}" for a, b in pairs)
         + ". What is the smallest possible makespan (the largest total load of any machine)?")
    return q, best


def tour(r: random.Random):
    n = 6
    c = [[0 if i == j else r.randint(10, 99) for j in range(n)] for i in range(n)]
    before = r.sample(list(itertools.combinations(range(1, n), 2)), 2)
    before = [p if r.random() < 0.5 else p[::-1] for p in before]
    best = 10 ** 9
    for perm in itertools.permutations(range(1, n)):
        pos = {x: i for i, x in enumerate(perm)}
        if any(pos[a] > pos[b] for a, b in before):
            continue
        path = (0,) + perm + (0,)
        best = min(best, sum(c[a][b] for a, b in zip(path, path[1:])))
    if best == 10 ** 9:
        return tour(r)
    names = "ABCDEF"
    q = ("A tour starts at A, visits every other city exactly once and returns to A. Travel costs depend on direction "
         "(row = from, column = to):\n     " + "  ".join(names) + "\n"
         + "\n".join(f"{names[i]}: " + " ".join(f"{c[i][j]:2d}" if i != j else " -" for j in range(n)) for i in range(n))
         + "\nOrder rules: " + "; ".join(f"{names[a]} must be visited before {names[b]}" for a, b in before)
         + "\nWhat is the minimum total cost of such a tour?")
    return q, best


def seating(r: random.Random):
    n = 6
    names = ["Ann", "Bo", "Cy", "Dee", "Eli", "Fay"]
    kinds = {
        "next": (lambda p, a, b: abs(p[a] - p[b]) == 1, "{a} sits next to {b}"),
        "apart": (lambda p, a, b: abs(p[a] - p[b]) != 1, "{a} does not sit next to {b}"),
        "left": (lambda p, a, b: p[a] < p[b], "{a} sits somewhere to the left of {b}"),
        "gap": (lambda p, a, b: abs(p[a] - p[b]) >= 3, "there are at least two people between {a} and {b}"),
    }
    while True:
        cons = [(r.choice(list(kinds)), *r.sample(range(n), 2)) for _ in range(4)]
        count = sum(all(kinds[k][0](p, a, b) for k, a, b in cons) for p in itertools.permutations(range(n)))
        if 8 <= count <= 120:
            break
    q = ("Six people (" + ", ".join(names) + ") sit in a row of six chairs, numbered left to right. Conditions: "
         + "; ".join(kinds[k][1].format(a=names[a], b=names[b]) for k, a, b in cons)
         + ". In how many different seatings are all conditions met?")
    return q, count


KINDS = [knapsack, schedule, tour, seating]


def problem(i: int):
    kind = KINDS[i % len(KINDS)]
    q, a = kind(random.Random(1000 + i))
    return kind.__name__, q, a


# ------------------------------------------------------------------ solving

SYSTEM = "You solve problems exactly. You have no tools. Your space is limited, so reason efficiently instead of listing every case. End your reply with one line of the form 'ANSWER: <integer>'."


def ask(llm: debate.LLM, messages: list, label: str) -> dict:
    before = llm.used
    msg, finish = llm.chat(messages, role=label, max_tokens=MAX_TOKENS, thinking=True)
    text = debate.strip_think(msg.get("content"))
    found = re.findall(r"ANSWER:\W*(-?[\d,]+)", text)
    return {"text": text, "answer": int(found[-1].replace(",", "")) if found else None, "tokens": llm.used - before,
            "finish": finish}


def prompt(q: str) -> list:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]


def majority(samples: list):
    votes = [s["answer"] for s in samples if s["answer"] is not None]
    return Counter(votes).most_common(1)[0][0] if votes else None      # ties go to the earliest answer


def solve(llm: debate.LLM, i: int) -> dict:
    kind, q, truth = problem(i)
    a = ask(llm, prompt(q), "solo-1")
    b = ask(llm, prompt(q), "solo-2")

    # debate
    cur, spent, exchanges = [a, b], a["tokens"] + b["tokens"], 0
    while cur[0]["answer"] != cur[1]["answer"] and exchanges < 2:
        exchanges += 1
        new = []
        for me, other in ((0, 1), (1, 0)):
            msgs = prompt(q) + [
                {"role": "assistant", "content": cur[me]["text"][-6000:] or "(no answer)"},
                {"role": "user", "content": "Another solver worked on the same problem and wrote:\n\n" + (cur[other]["text"][-6000:] or "(no answer)")
                    + "\n\nOne or both of you may be wrong. Check both solutions step by step, then give your answer."},
            ]
            new.append(ask(llm, msgs, f"debate-{'AB'[me]}{exchanges}"))
        spent += sum(x["tokens"] for x in new)
        cur = new
    finals = [x["answer"] for x in cur if x["answer"] is not None]
    debated = finals[0] if finals else None

    # vote with at least the same budget
    samples = [a, b]
    while sum(s["tokens"] for s in samples) < spent and len(samples) < MAX_SAMPLES:
        samples.append(ask(llm, prompt(q), f"vote-{len(samples) + 1}"))

    # self-revision with the same budget
    last, used, steps = a, a["tokens"], 0
    while used < spent and steps < MAX_SAMPLES:
        steps += 1
        msgs = prompt(q) + [
            {"role": "assistant", "content": last["text"][-6000:] or "(no answer)"},
            {"role": "user", "content": "Your answer may be wrong. Check your solution critically, step by step, then give your answer."},
        ]
        new = ask(llm, msgs, f"revise-{steps}")
        used += new["tokens"]
        last = new if new["answer"] is not None else last

    return {"i": i, "kind": kind, "truth": truth,
            "single": a["answer"], "debate": debated, "vote": majority(samples), "revise": last["answer"],
            "tokens": {"single": a["tokens"], "debate": spent, "vote": sum(s["tokens"] for s in samples), "revise": used},
            "disagreed": a["answer"] != b["answer"], "exchanges": exchanges}


# ------------------------------------------------------------------ report

METHODS = ["single", "debate", "vote", "revise"]


def report() -> str:
    path = OUT / "results.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    if not rows:
        return "no results yet"
    out = [f"{len(rows)} problems; first two answers differed in {sum(r['disagreed'] for r in rows)}", "",
           "| method | correct | output tokens |", "|---|---|---|"]
    for m in METHODS:
        out.append(f"| {m} | {sum(r[m] == r['truth'] for r in rows)}/{len(rows)} | {sum(r['tokens'][m] for r in rows)} |")
    for other in ("vote", "revise", "single"):
        won = sum(r["debate"] == r["truth"] != r[other] for r in rows)
        lost = sum(r[other] == r["truth"] != r["debate"] for r in rows)
        n = won + lost
        p = min(1.0, 2 * sum(comb(n, k) for k in range(min(won, lost) + 1)) / 2 ** n) if n else 1.0
        out.append(f"\ndebate vs {other}: debate alone right on {won}, {other} alone right on {lost} (sign test p={p:.2f})")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        print(report())
        return
    llm = debate.LLM(OUT / ("pilot.jsonl" if args.pilot else "log.jsonl"))
    if args.pilot:
        for i in range(len(KINDS)):
            kind, q, truth = problem(i)
            a = ask(llm, prompt(q), kind)
            print(f"PILOT {kind}: truth={truth} got={a['answer']} tokens={a['tokens']}", flush=True)
        return
    path = OUT / "results.jsonl"
    done = {json.loads(l)["i"] for l in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    for i in range(args.n):
        if i in done:
            continue
        row = solve(llm, i)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(f"PROBLEM {i} {row['kind']}: truth={row['truth']} " + " ".join(f"{m}={row[m]}" for m in METHODS), flush=True)
    print(report())


if __name__ == "__main__":
    main()
