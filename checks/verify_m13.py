"""Print reproducible M13 evidence from disposable authenticated fixtures only."""
import json
from collections import Counter
from contextlib import contextmanager

from server.test_personal import API, Personal
from server.test_m8 import _setup_two_models


@contextmanager
def fixture():
    sample = Personal()
    try:
        sample.setUp()
        yield sample
    finally:
        sample.doCleanups()


def main():
    with fixture() as sample:
        print("V61 · synthetic, equal time and quality")
        print("cold", sample.ids())
        sample.start()
        sample.follow()
        for mode in ("recommend", "latest", "hot"):
            print(mode, sample.ids(mode))
        for action in ("disable", "resume", "reset"):
            sample.c.put("/v1/interests/control", json={"action": action}).raise_for_status()
            print(action, sample.ids())
    with fixture() as sample:
        sample.pool()
        print("V62 · 62 candidates")
        for style in ("focused", "explore", "balanced"):
            sample.c.put(API, json={"style": style}).raise_for_status()
            posts = sample.twenty()
            print(style, dict(Counter(p["recommendation"]["bucket"] for p in posts)))
            for page in (posts[:10], posts[10:]):
                print([p["id"] for p in page], "sources", len({p["source"] for p in page}),
                      "topics", dict(Counter(p["recommendation"]["topic"] for p in page)))
        print("V65 · synthetic parity votes, not human judgments")
        blind = sample.c.post(API + "/comparisons").json()
        ratings = {str(p["id"]): p["id"] % 2 == 0 for p in blind["items"]}
        result = sample.c.put(API + "/comparisons/" + blind["sample"], json=ratings)
        result.raise_for_status()
        models = _setup_two_models(sample.c)
        for binding in ("b1", "b3"):
            sample.c.put("/v1/ai/policies/score", json=dict(mode="pinned",
                primary_binding_id=models[binding]["id"], fallback_binding_ids=[])).raise_for_status()
            replay = sample.c.put(API + "/comparisons/" + blind["sample"], json=ratings)
            if replay.json() != result.json():
                raise RuntimeError("Model selection changed a frozen comparison")
        if sample.c.get("/v1/ai/ledger").json()["items"]:
            raise RuntimeError("Comparison created AI charges")
        print("AI off, pinned model-a, pinned model-b: identical frozen groups, zero ledger entries")
        print("distinct", len(ratings), json.dumps(result.json(), ensure_ascii=False, indent=2))
    with fixture() as sample:
        sample.pool(narrow=True)
        sample.c.put(API, json={"style": "focused"}).raise_for_status()
        print("V62 · single known topic")
        for post in sample.twenty():
            note = post["recommendation"]
            print(post["id"], note["bucket"], note["topic"], *note["relaxed"])


if __name__ == "__main__":
    main()
