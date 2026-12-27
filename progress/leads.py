"""Possible connections within one roadmap, for the writing model to judge.

EpsilonEridani's Pages workflow publishes `decl-leads.json` in the documentation tree: pairs of
definitions that share partners in theorem statements while no statement mentions both, ranked by a
script from the compiled library (`scripts/decl_leads.py` there defines the ranking and its limits).
This module picks the pairs that belong to the roadmap being reported and attaches what is needed to
judge one: the docstrings of both definitions, their documentation links, and any theorem already
proved for a near-copy of either.

A pair is a place to look, never a fact about the window. So it is kept apart from the declarations
in the facts file, and nothing here may cost a report: when the published list is missing, malformed
or from another build, the outcome is an empty list and a reason.
"""

from . import facts, window
from .docs import DocsError

LEADS_PATH = "decl-leads.json"
NAMESPACE = "EpsilonEridani."  # the list omits this prefix from every name

# How many pairs one report is offered. Two gaps confirmed by hand in EpsilonEridani#719 stood 7th
# and 21st among CollinearEvolution's pairs, so a list of ten would have missed one.
MAX_PAIRS = 25
MAX_NEAR_COPIES = 3


def _load(docs, docs_sha):
    """The rows of the published list, checked to describe the documented commit."""
    for refetch in (False, True):
        data = docs.read_json(LEADS_PATH, refetch=refetch)
        # A cached copy can be one deploy behind the pages, so a mismatch is re-read once.
        if isinstance(data, dict) and data.get("library_commit") == docs_sha:
            return data["leads"]
    raise DocsError(f"{LEADS_PATH} does not describe the documented commit {docs_sha[:7]}")


class _Describer:
    """Looks definitions up in the published documentation."""

    def __init__(self, docs, docs_sha, repo_dir):
        self.docs, self.docs_sha, self.repo_dir = docs, docs_sha, repo_dir
        self._sources = {}

    def name(self, short, module=None):
        """The documented full name behind a name of the list, or None if absent or ambiguous."""
        found = []
        for full in (NAMESPACE + short, short):
            page = self.docs.module_of(full)
            if page and module in (None, page.removesuffix(".html").replace("/", ".")):
                found.append(full)
        return found[0] if len(found) == 1 else None

    def url(self, full):
        return f"{self.docs.base}/{self.docs.module_of(full)}#{full}"

    def _source(self, path):
        if path not in self._sources:
            self._sources[path] = window.git(
                ["show", f"{self.docs_sha}:{path}"], self.repo_dir
            )
        return self._sources[path]

    def definition(self, short, module):
        """Name, kind, link and docstring of a definition, or None when it has no published page."""
        full = self.name(short, module)
        info = full and self.docs.declarations(self.docs.module_of(full)).get(full)
        if not info or info["start"] is None:
            return None
        doc = facts.docstring_in(
            self._source(info["file"]), info["start"], info["end"]
        )
        return {
            "name": full,
            "kind": info["kind"],
            "url": info["url"],
            "doc": doc[: facts.MAX_DOC_CHARS],
        }

    def near_copy(self, bridge):
        """A theorem that connects one side of a pair to a near-copy of the other side."""
        full = self.name(bridge["theorem"])
        return {
            "definition": bridge["of"],
            "near_copy": bridge["twin"],
            "connected_to": bridge["with"],
            "theorem": full or bridge["theorem"],
            "url": self.url(full) if full else None,
        }


def _pairs(area, rows, describe):
    out = []
    for row in rows:
        # `linked`: a theorem already relates the two one definition further down or in its proof.
        if row["linked"] or area not in row["roadmaps"]:
            continue
        a, b = (
            describe.definition(name, module)
            for name, module in zip((row["a"], row["b"]), row["modules"])
        )
        if a is None or b is None:
            continue
        out.append(
            {
                "a": a,
                "b": b,
                "via": row["via"],
                "proved_for_a_near_copy": [
                    describe.near_copy(t) for t in row["twin_bridges"][:MAX_NEAR_COPIES]
                ],
            }
        )
        if len(out) == MAX_PAIRS:
            break
    return out


def collect(area, docs, docs_sha, repo_dir):
    """`{"pairs": [...], "note": str}` for one roadmap, best first. Never raises for a bad list."""
    try:
        rows = _load(docs, docs_sha)
        pairs = _pairs(area, rows, _Describer(docs, docs_sha, repo_dir))
    except (DocsError, window.GitError) as exc:
        return {"pairs": [], "note": str(exc)}
    except (KeyError, TypeError, ValueError) as exc:
        return {
            "pairs": [],
            "note": f"{LEADS_PATH} is malformed: {type(exc).__name__}: {exc}",
        }
    return {
        "pairs": pairs,
        "note": "Unchecked: ranked by a script, not known to be missing or worth proving.",
    }
