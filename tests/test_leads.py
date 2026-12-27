"""Tests for the possible connections attached to the facts: selection, lookup, and never failing."""

import contextlib
import io
import json
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from progress import cli, leads  # noqa: E402
from progress import docs as docs_mod  # noqa: E402
from progress import facts as facts_mod  # noqa: E402
from progress.docs import Docs, DocsError  # noqa: E402

failures = []


def check(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        failures.append(name)
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    else:
        print(f"ok   {name}")


REPO = tempfile.TemporaryDirectory()
SOURCE = "/-- The first. More. -/\ndef f := 1\n/-- The second. -/\ndef g := 2\n"


def _git(*args):
    return subprocess.run(
        ["git", "-C", REPO.name, "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


_git("init", "-q")
(pathlib.Path(REPO.name) / "EpsilonEridani").mkdir()
(pathlib.Path(REPO.name) / "EpsilonEridani/M.lean").write_text(SOURCE)
_git("add", ".")
_git("commit", "-qm", "x")
SHA = _git("rev-parse", "HEAD")


def decl(name, start):
    return (
        f'<div class="decl" id="{name}"><div class="gh_link"><a href="https://github.com/o/r/blob/'
        f'{SHA}/EpsilonEridani/M.lean#L{start}-L{start + 1}">s</a></div>'
        f'<span class="decl_kind">def</span></div>'
    )


PAGE = decl("EpsilonEridani.f", 1) + decl("EpsilonEridani.g", 3) + decl("Up.g", 3)
NAMES = ("EpsilonEridani.f", "EpsilonEridani.g", "Up.g", "EpsilonEridani.f_g'")
INDEX = {
    "declarations": {n: {"docLink": f"./EpsilonEridani/M.html#{n}"} for n in NAMES}
}
M = "EpsilonEridani.M"


def row(**over):
    base = {
        "a": "f",
        "b": "g",
        "modules": [M, M],
        "via": ["h"],
        "linked": False,
        "twin_bridges": [],
        "roadmaps": ["PDE"],
    }
    return {**base, **over}


def collect(rows=None, area="PDE", published=None, **pages):
    """`leads.collect` against a canned site; `published` replaces the list's raw text(s)."""
    texts = published or [json.dumps({"library_commit": SHA, "leads": rows})]
    served = []

    def opener(url):
        rel = url.split("/docs/", 1)[1]
        if rel == leads.LEADS_PATH:
            served.append(rel)
            text = texts[min(len(served), len(texts)) - 1]
            if text is None:
                raise DocsError("HTTP Error 404: Not Found")
            return text
        return {
            docs_mod.INDEX_PATH: json.dumps(INDEX),
            "EpsilonEridani/M.html": PAGE,
        }[rel]

    docs = Docs(base="https://example.test/docs", cache_dir="/dev/null/x", opener=opener)
    return leads.collect(area, docs, SHA, REPO.name)


def test_a_pair_carries_what_the_model_needs_to_judge_it():
    (pair,) = collect([row()])["pairs"]
    assert pair["a"] == {
        "name": "EpsilonEridani.f",
        "kind": "def",
        "url": "https://example.test/docs/EpsilonEridani/M.html#EpsilonEridani.f",
        "doc": "The first.",
    }, pair
    assert pair["b"]["doc"] == "The second." and pair["via"] == ["h"], pair


def test_only_the_roadmaps_own_unlinked_pairs_are_kept():
    rows = [row(roadmaps=["Other"]), row(roadmaps=[]), row(linked=True)]
    assert collect(rows)["pairs"] == []
    assert len(collect(rows + [row(roadmaps=["Other", "PDE"])])["pairs"]) == 1


def test_the_published_order_is_kept_and_the_count_bounded():
    rows = [row(via=[str(i)]) for i in range(leads.MAX_PAIRS + 5)]
    got = collect(rows)["pairs"]
    assert [p["via"] for p in got] == [[str(i)] for i in range(leads.MAX_PAIRS)]


def test_a_definition_that_cannot_be_linked_drops_its_pair():
    assert collect([row(b="undocumented")])["pairs"] == []
    assert collect([row(modules=[M, "EpsilonEridani.Elsewhere"])])["pairs"] == []


def test_a_name_outside_the_project_namespace_is_found():
    assert collect([row(b="Up.g")])["pairs"][0]["b"]["name"] == "Up.g"


def test_a_theorem_for_a_near_copy_is_named_and_linked_when_documented():
    bridge = {"twin": "f'", "of": "f", "with": "g", "cosine": 0.9}
    rows = [row(twin_bridges=[{**bridge, "theorem": t} for t in ("f_g'", "private_one")])]
    known, private = collect(rows)["pairs"][0]["proved_for_a_near_copy"]
    assert known["theorem"] == "EpsilonEridani.f_g'" and known["url"].endswith("f_g'"), known
    assert (known["definition"], known["near_copy"], known["connected_to"]) == ("f", "f'", "g")
    assert private["theorem"] == "private_one" and private["url"] is None, private


def test_a_list_from_another_build_is_reread_once_then_refused():
    old = json.dumps({"library_commit": "0" * 40, "leads": [row()]})
    new = json.dumps({"library_commit": SHA, "leads": [row()]})
    assert len(collect(published=[old, new])["pairs"]) == 1
    got = collect(published=[old, old])
    assert got["pairs"] == [] and "does not describe" in got["note"], got


def test_a_bad_list_costs_the_pairs_and_not_the_report():
    for text, why in (
        (None, "404"),
        ("{", "not JSON"),
        ("[]", "does not describe"),
        (json.dumps({"library_commit": SHA}), "malformed"),
        (json.dumps({"library_commit": SHA, "leads": [{"a": "f"}]}), "malformed"),
        (json.dumps({"library_commit": SHA, "leads": [None]}), "malformed"),
        (json.dumps({"library_commit": SHA, "leads": 3}), "malformed"),
        (json.dumps({"library_commit": SHA, "leads": [row(modules=[])]}), "malformed"),
    ):
        got = collect(published=[text])
        assert got["pairs"] == [] and why in got["note"], (text, got)


def test_the_facts_command_writes_the_leads():
    """`facts` reads the declarations and the leads from one `Docs`, so from one build."""
    seen = {}
    spine = {"docs_sha": SHA, "declarations": [], "files": []}
    old = facts_mod.collect, leads.collect
    facts_mod.collect = lambda *a, docs=None, **k: seen.update(facts=docs) or dict(spine)
    leads.collect = lambda area, docs, sha, repo: (
        seen.update(leads=docs, args=(area, sha, repo)) or {"pairs": [], "note": "why not"}
    )
    try:
        with tempfile.TemporaryDirectory() as tmp:
            plan, out = pathlib.Path(tmp, "plan.json"), pathlib.Path(tmp, "facts.json")
            plan.write_text(
                json.dumps({"roadmap": "PDE", "from_sha": "a", "to_sha": SHA, "prs": [1]})
            )
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                rc = cli.main(["facts", "--plan", str(plan), "--code-dir", "C", "--out", str(out)])
            written = json.loads(out.read_text())
    finally:
        facts_mod.collect, leads.collect = old
    assert rc == 0 and written["leads"] == {"pairs": [], "note": "why not"}, written
    assert seen["facts"] is seen["leads"] and seen["args"] == ("PDE", SHA, "C"), seen
    assert "why not" in said.getvalue(), said.getvalue()


for _name, _fn in sorted(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        check(_name, _fn)

print()
if failures:
    print(f"{len(failures)} failure(s): {', '.join(failures)}")
    sys.exit(1)
print("all tests passed")
