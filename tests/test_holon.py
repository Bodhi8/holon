import json

import pytest
import yaml

from holon import Brain, ask, consolidate, evaluate
import holon.operators as operators
from holon import ledger
from holon.activation import all_woken, wake
from holon.operators import Proposal, apply
from holon.units import chunk_note


def test_chunking_splits_bullets_and_reads_source():
    units = chunk_note("a.md", "---\nsource: user\n---\n# Head\n- one thing\n- two\n  continued\n\npara line\n")
    assert [u.text for u in units] == ["- one thing", "- two\n  continued", "para line"]
    assert all(u.source == "user" and u.heading == "Head" for u in units)
    again = chunk_note("a.md", "---\nsource: user\n---\n# Head\n- one thing\n")
    assert again[0].id == units[0].id  # ids depend on content, not position


def test_query_wakes_only_cells_it_reaches(vault):
    b = Brain(vault)
    woken = all_woken(wake(b, "sourdough bulk ferment folds"))
    assert "recipes" in woken
    assert "staff" not in woken
    assert len(woken) <= b.settings["budget"]


def test_answer_cites_the_right_unit(vault):
    b = Brain(vault)
    res = ask(b, "how long does sourdough proof in the cooler", log=False)
    assert res["results"][0]["path"] == "Recipes/Sourdough.md"
    assert "14 hours" in res["results"][0]["text"]
    assert res["results"][0]["cite"].startswith("[[Sourdough")


def test_edges_spread_activation_to_neighbours(vault):
    b = Brain(vault)
    # Suppliers links to Rye and Croissant notes, so the importer gave it an edge to recipes
    assert b.edge("suppliers", "recipes") > 0
    lv = wake(b, "delivery schedule from the flour supplier")
    assert lv.activation["recipes"] > lv.seed["recipes"]


def test_protected_notes_are_user_stated(vault):
    b = Brain(vault)
    rules = b.cells["rules"]
    assert rules.units and all(b.is_protected(u) for u in rules.units)
    assert not any(b.is_protected(u) for u in b.cells["recipes"].units)


def test_ledger_chain_detects_tampering(tmp_path):
    p = tmp_path / "score.jsonl"
    ledger.append(p, {"kind": "seal", "x": 1})
    ledger.append(p, {"kind": "grade", "x": 2})
    assert ledger.verify(p) == (True, "ok")
    lines = p.read_text().splitlines()
    rec = json.loads(lines[0])
    rec["x"] = 99
    lines[0] = json.dumps(rec, sort_keys=True)
    p.write_text("\n".join(lines) + "\n")
    ok, msg = ledger.verify(p)
    assert not ok and "changed" in msg


def _only(monkeypatch, proposals):
    import holon.grade as grade

    monkeypatch.setattr(grade, "propose", lambda brain, **kw: proposals)


def test_harmful_change_is_rolled_back_and_logged(vault, monkeypatch):
    b = Brain(vault)
    # Moving the "day-old bread" rule into Staff hides it from the question that expects it.
    target = next(u for u in b.cells["rules"].units if "day-old" in b.units[u].text)
    before = (b.cells["rules"].dir / "graph.json").read_text()
    _only(monkeypatch, [Proposal("migrate", "rules", {"unit": target, "to": "staff"}, "test")])
    rep = consolidate(vault, log=lambda *_: None)
    assert rep["kept"] == [] and len(rep["rolled_back"]) == 1
    assert (b.cells["rules"].dir / "graph.json").read_text() == before
    log = ledger.read(b.cells["rules"].dir / "score.jsonl")
    assert [r["kind"] for r in log] == ["seal", "grade"] and log[1]["kept"] is False
    assert ledger.verify(b.cells["rules"].dir / "score.jsonl")[0]


def test_helpful_change_is_kept(vault, monkeypatch):
    # Put a sourdough fact in the wrong cell, and ask a standing question that needs it.
    (vault / "Staff" / "Misfiled.md").write_text("- Sourdough levain build: 50 g starter, 100 g flour, 100 g water.\n")
    # seed on membranes only, so a unit in the wrong cell really is hard to reach
    hy = vault / ".holon" / "holon.yaml"
    hy.write_text(hy.read_text().replace("index_weight: 0.7", "index_weight: 0.0"))
    b = Brain(vault)
    assert b.settings["index_weight"] == 0.0
    uid = next(u for u in b.units if b.units[u].path == "Staff/Misfiled.md")
    qs = b.standing() + [{"q": "sourdough levain starter build grams", "expect": [uid], "origin": "user"}]
    (b.hdir / "standing.yaml").write_text(yaml.safe_dump(qs))
    base = evaluate(vault, b.hdir)
    assert "sourdough levain starter build grams" in base["missed"]
    _only(monkeypatch, [Proposal("migrate", "staff", {"unit": uid, "to": "recipes"}, "test")])
    rep = consolidate(vault, log=lambda *_: None)
    assert len(rep["kept"]) == 1
    b2 = Brain(vault)
    assert uid in b2.cells["recipes"].units and uid not in b2.cells["staff"].units
    assert rep["final"]["recall"] > base["recall"]


def test_change_touching_a_user_stated_unit_is_refused(vault, monkeypatch):
    b = Brain(vault)
    rules = b.cells["rules"].units
    p = Proposal("merge", "rules", {"keep": rules[0], "hide": rules[1]}, "test", touches=[rules[1]])
    _only(monkeypatch, [p])
    rep = consolidate(vault, log=lambda *_: None)
    assert rep["kept"] == [] and rep["rolled_back"][0]["reason"] == "protected unit"


def test_divide_makes_a_child_cell_that_wakes_on_its_own(vault):
    b = Brain(vault)
    members = [u for u in b.cells["recipes"].units if "sourdough" in b.units[u].tokens]
    assert len(members) >= 5
    p = Proposal("divide", "recipes", {"child": "sourdough", "units": members,
                                       "keywords": ["sourdough", "ferment", "proof"], "name": "Recipes: sourdough"}, "test")
    apply(p, b.hdir)
    b2 = Brain(vault)
    assert "recipes/sourdough" in b2.cells
    assert set(members) == set(b2.cells["recipes/sourdough"].units)
    assert not set(members) & set(b2.cells["recipes"].units)
    res = ask(b2, "sourdough proof overnight cooler", log=False)
    assert "recipes/sourdough" in res["woken"]
    assert res["results"][0]["cell"] == "recipes/sourdough"


def test_proposals_from_usage(vault):
    b = Brain(vault)
    # an edge that no query will use, so it should come up for decay
    meta, body = operators.read_meta(b.cells["staff"].dir)
    meta["neighbours"] = {"decisions": 0.3}
    operators.write_meta(b.cells["staff"].dir, meta, body)
    b = Brain(vault)
    for q in ["flour supplier delivery and rye bread", "rye flour from prairie mills",
              "croissant butter supplier order", "butter for croissant lamination",
              "sourdough bake temperature", "staff shift schedule"]:
        ask(b, q)
    props = operators.propose(Brain(vault))
    ops = {p.op for p in props}
    assert "strengthen" in ops
    assert "decay" in ops


def test_standing_questions_seeded_from_bold_leads(vault):
    qs = Brain(vault).standing()
    assert any("Prairie Mills" in q["q"] for q in qs)
    r = evaluate(vault, Brain(vault).hdir)
    assert r["n"] == len(qs) and r["recall"] >= 0.8


def test_cli_round_trip(vault, capsys):
    from holon.cli import main

    main(["--vault", str(vault), "ask", "allergen", "labels", "on", "shelf", "tags"])
    out = capsys.readouterr().out
    assert "Rules" in out
    main(["--vault", str(vault), "accept", "1"])
    assert Brain(vault).standing()[-1]["origin"] == "user"
    main(["--vault", str(vault), "status"])
    assert "rules:" in capsys.readouterr().out


def test_mcp_server_builds(vault):
    pytest.importorskip("mcp")
    from holon.mcp_server import build_server

    assert build_server(vault) is not None


def test_merge_never_drops_a_unique_link(tmp_path):
    from conftest import PLAN, write_vault
    from holon.importer import build

    v = write_vault(tmp_path / "b")
    (v / "Recipes" / "Docs.md").write_text(
        "- Recipe card for the sourdough loaf, laminated copy kept at the bench: [open](https://example.com/a)\n"
        "- Recipe card for the sourdough loaf, laminated copy kept at the bench: [open](https://example.com/b)\n")
    build(v, PLAN)
    props = [p for p in operators.propose(Brain(v)) if p.op == "merge"]
    assert not props


# ---------------------------------------------------------------- learning (v0.2)
from holon.grade import learn, make_probes


def test_probes_are_deterministic_and_mostly_answerable(vault):
    b = Brain(vault)
    p1, p2 = make_probes(b), make_probes(Brain(vault))
    assert p1 == p2 and len(p1) >= 10
    r = evaluate(vault, b.hdir, p1)
    assert r["probe_recall"] >= 0.8


def test_guard_refuses_a_change_that_breaks_a_standing_question(vault, monkeypatch):
    b = Brain(vault)
    target = next(u for u in b.cells["recipes"].units if "14 hours" in b.units[u].text)
    other = next(u for u in b.cells["recipes"].units if "egg wash" in b.units[u].text)
    qs = b.standing() + [{"q": "sourdough proof overnight cooler", "expect": [target], "origin": "user"}]
    (b.hdir / "standing.yaml").write_text(yaml.safe_dump(qs))
    _only(monkeypatch, [Proposal("merge", "recipes", {"keep": other, "hide": target}, "test")])
    rep = consolidate(vault, log=lambda *_: None)
    assert rep["kept"] == []
    assert "would break" in rep["rolled_back"][0]["reason"]


def test_tune_can_change_the_learning_rules(vault, monkeypatch):
    hy = vault / ".holon" / "holon.yaml"
    hy.write_text(hy.read_text().replace("budget: 4", "budget: 1").replace("index_weight: 0.7", "index_weight: 0.0"))
    before = evaluate(vault, vault / ".holon", make_probes(Brain(vault)))
    _only(monkeypatch, [Proposal("tune", "*", {"scope": "brain", "key": "index_weight", "value": 0.7, "was": 0.0},
                                 "test")])
    rep = consolidate(vault, log=lambda *_: None)
    assert len(rep["kept"]) == 1
    assert Brain(vault).settings["index_weight"] == 0.7
    assert rep["final"]["score"] > before["score"]
    assert ledger.verify(vault / ".holon" / "score.jsonl")[0]


def test_unclaimed_notes_land_in_the_catch_all_cell(vault):
    (vault / "Misc").mkdir()
    (vault / "Misc" / "Oven.md").write_text("- Deck oven service is booked every March with Midwest Ovens.\n")
    b = Brain(vault)
    uid = next(u for u in b.units if b.units[u].path == "Misc/Oven.md")
    assert b.owner(uid) == "unfiled"
    assert "unfiled" in ask(b, "deck oven service midwest", log=False)["woken"]


def test_learn_improves_or_holds_and_never_loses_a_standing_question(vault):
    b = Brain(vault)
    for q in ["sourdough bake temperature", "croissant butter supplier order", "rye flour from prairie mills",
              "staff shift schedule", "payroll friday", "allergen labels", "sourdough proof cooler"]:
        ask(b, q)
    before = evaluate(vault, b.hdir)
    rep = learn(vault, rounds=3, log=lambda *_: None)
    after = evaluate(vault, b.hdir)
    assert rep["rounds"] >= 1
    assert rep["end"]["score"] >= rep["start"]["score"]
    assert set(before["passed"]) <= set(after["passed"])
    for cid, c in Brain(vault).cells.items():
        if (c.dir / "score.jsonl").exists():
            assert ledger.verify(c.dir / "score.jsonl")[0], cid


def test_cli_miss_records_what_should_have_been_found(vault, capsys):
    from holon.cli import main

    main(["--vault", str(vault), "ask", "when", "is", "the", "bread", "delivered"])
    main(["--vault", str(vault), "miss", "Delivery", "on", "Tuesdays", "and", "Fridays"])
    last = Brain(vault).standing()[-1]
    assert last["origin"] == "user-miss" and "Tuesdays" in last["hint"]
