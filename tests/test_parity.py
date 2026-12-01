"""تكافؤ مع المحرك الأصلي (core.js). اللقطة parity_snapshot.json تُولَّد بـ: node tests/parity.js > tests/parity_snapshot.json"""
import json
import pathlib
from app.engines.name_engine import class_relation, name_similarity

SNAP = json.loads((pathlib.Path(__file__).parent / "parity_snapshot.json").read_text(encoding="utf8"))


def test_name_similarity_matches_js():
    bad = []
    for a, b, score, dom, ph, orth, sem in SNAP["pairs"]:
        r = name_similarity(a, b)
        got = (r["score"], r["scores"]["phonetic"], r["scores"]["orthographic"], r["scores"]["semantic"])
        if r["dominant"] != dom or any(abs(x - y) > 1e-9 for x, y in zip(got, (score, ph, orth, sem))):
            bad.append((a, b, got, (score, ph, orth, sem), r["dominant"], dom))
    assert not bad, bad[:5]


def test_class_relation_matches_js():
    for a, b, f in SNAP["rel"]:
        assert class_relation(a, b)["factor"] == f
