"""Per-machine profile: the few things that depend on how one manual is written, learned from the manual itself.

  shapes      identifier shapes of its table rows, e.g. [["AF", 5], ["pr", 4]] = F01018, A07890, p0294, r0002 (none: no code tables)
  footer      regex of the running page header/footer lines (they are dropped from answers)
  min_cosine  similarity below which a question is "not about this machine" (calibrated against off-topic questions)

build_index.py writes it into data/index/equipment.json at ingest; a machine without one gets it derived here at start-up,
and the project's first manual (SINAMICS G120C) keeps the values it was tuned with. Nothing else in the pipeline knows a vendor.
"""
import contextvars
import re
from collections import Counter

SIEMENS = {"shapes": [["AF", 5], ["pr", 4]], "footer": r"(SINAMICS|Operating Instructions)", "min_cosine": 0.55}
NEVER = re.compile(r"(?!x)x")
ROW_HEAD = re.compile(r"^([A-Za-z]{0,3})(\d{2,6})\s{2,}\S")
OFF_TOPIC = ["what is the weather today", "best pizza recipe", "who won the football match yesterday", "how do I file my taxes",
             "bugün hava nasıl", "en iyi pizza tarifi", "dün akşamki maç kaç kaç bitti", "wie wird das Wetter morgen", "capital of France",
             "translate this poem into Spanish", "how to train a puppy", "bitcoin price"]


class Profile:
    def __init__(self, shapes=(), footer="", min_cosine=0.55):
        self.shapes = [[c, int(n)] for c, n in shapes]
        self.min_cosine = float(min_cosine)
        alts = [f"[{re.escape(c)}]\\d{{{n}}}" for c, n in self.shapes]
        self.code = "(?:" + "|".join(alts) + ")" if alts else "(?!x)x"
        self.ids = re.compile(r"\b(?:" + self.code + r"|[A-Za-z]\d{3,6})\b", re.I)  # the machine's codes, and any other code-like token: a code the manual never mentions gets no answer
        self.row = re.compile(self.code + r"\s{2,}\S")
        self.footer = re.compile(footer) if footer else NEVER
        self._loose = [(re.compile(rf"\b([{re.escape(c)}])-?(\d{{{max(n - 1, 1)},{n}}})\b", re.I), c, n) for c, n in self.shapes]

    def canon(self, code):
        """f1018 -> F01018 style: the letters and digit count the manual itself uses."""
        for c, n in self.shapes:
            if code[:1].lower() in c.lower():
                letter = next(x for x in c if x.lower() == code[0].lower())
                return letter + code[1:]
        return code

    def normalize(self, q):
        """f1018 / F-1018 / f01018 -> F01018: a technician's typing must reach the same row as the manual's spelling."""
        for rx, c, n in self._loose:
            q = rx.sub(lambda m: next(x for x in c if x.lower() == m.group(1).lower()) + m.group(2).zfill(n), q)
        return q

    def dump(self):
        return {"shapes": self.shapes, "footer": self.footer.pattern if self.footer is not NEVER else "", "min_cosine": self.min_cosine}


DEFAULT = Profile(**SIEMENS)
CURRENT = contextvars.ContextVar("profile", default=DEFAULT)


def now():
    return CURRENT.get()


def derive(chunks):
    """Learn shapes and footer from one machine's manual chunks."""
    manual = [c for c in chunks if c["source_type"] == "manual"]
    # identifier shapes: the first column of lines that look like table rows; a shape must recur (>= 4 distinct codes) and have a letter
    groups = {}  # digit count -> {first letter: distinct numbers} (one-letter prefixes only; a repeated line is not a table)
    for c in manual:
        for line in c["text"].split("\n"):
            m = ROW_HEAD.match(line)
            if m and len(m.group(1)) == 1:
                groups.setdefault(len(m.group(2)), {}).setdefault(m.group(1), set()).add(m.group(2))
    shapes = [["".join(sorted(ch for ch, v in cnt.items() if len(v) >= 2)), n] for n, cnt in sorted(groups.items()) if sum(len(v) for v in cnt.values()) >= 4]
    shapes = [s for s in shapes if s[0]]
    if not shapes:  # no code tables: still recognise a code written in the text, so a question about it is looked up exactly (and refused if the manual lacks it)
        loose = {}
        for c in manual:
            for m in re.finditer(r"\b([A-Za-z])(\d{3,6})\b", c["text"]):
                loose.setdefault(len(m.group(2)), set()).add(m.group(1))
        shapes = [["".join(sorted(v)), n] for n, v in sorted(loose.items())]
    # footer: a line that (digits aside) closes or opens a large share of the pages
    pages = {(c["doc_id"], c["page"]) for c in manual}
    where = {}
    for c in manual:
        for line in c["text"].split("\n"):
            s = line.strip()
            if 6 <= len(s) <= 80 and not re.fullmatch(r"[\d\W]+", s):
                where.setdefault(re.sub(r"\d+", "#", s), set()).add((c["doc_id"], c["page"]))
    common = [k for k, v in where.items() if len(v) >= max(5, 0.25 * len(pages))]
    footer = "(" + "|".join(sorted((re.escape(k).replace("\\#", r"\d+") for k in common), key=len, reverse=True)[:6]) + ")" if common else ""
    return Profile(shapes, footer)


def calibrate(vecs, embed_fn, margin=0.07):
    """min_cosine = best similarity any off-topic question reaches against this machine's vectors + a margin (floor .5, cap .7)."""
    import numpy as np

    v = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
    top = []
    for q in OFF_TOPIC:
        e = np.asarray(embed_fn(q), dtype="float32")
        top.append(float((v @ (e / np.linalg.norm(e))).max()))
    return round(min(0.7, max(0.5, max(top) + margin)), 2)


def of_machine(equipment_id, chunks, registry):
    """The profile to use for a machine: its stored one, else the first manual's, else one derived from the manual."""
    stored = registry.get(equipment_id, {}).get("profile")
    if stored:
        return Profile(**stored)
    if equipment_id == "SINAMICS-G120C":
        return DEFAULT
    return derive([c for c in chunks if c["equipment_id"] == equipment_id])
