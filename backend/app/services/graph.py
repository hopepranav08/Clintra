"""Entity co-occurrence graph from PubTator annotations.

Nodes are entities (gene, chemical, disease, variant); a node's `count` is how many papers
mention it. An edge joins two entities mentioned in the same paper; its `weight` is the
number of such papers.
"""

from collections import defaultdict
from itertools import combinations

KEEP_TYPES = {"Gene", "Chemical", "Disease", "Variant", "Mutation"}
MAX_NODES = 40
MAX_EDGES = 150
ABSTRACT_PASSAGES = {"title", "abstract", "front"}


def _key(ann: dict) -> tuple[str, str, str] | None:
    info = ann.get("infons") or {}
    etype = info.get("type")
    if etype == "Mutation":
        etype = "Variant"
    if etype not in KEEP_TYPES | {"Species"}:
        return None
    ident = info.get("normalized_id") or info.get("identifier")
    label = (info.get("name") or ann.get("text") or "").strip()
    if not label:
        return None
    key = f"{etype}:{ident}" if ident and ident != "-" else f"{etype}:{label.lower()}"
    return key, etype, label


def build_graph(documents: list[dict]) -> dict:
    labels: dict[str, tuple[str, str]] = {}
    papers_by_node: dict[str, set[str]] = defaultdict(set)
    nodes_by_paper: dict[str, set[str]] = {}

    for doc in documents:
        pmid = str(doc.get("pmid") or doc.get("id"))
        found: set[str] = set()
        for passage in doc.get("passages") or []:
            if (passage.get("infons") or {}).get("type") not in ABSTRACT_PASSAGES:
                continue
            for ann in passage.get("annotations") or []:
                k = _key(ann)
                if k is None:
                    continue
                key, etype, label = k
                labels.setdefault(key, (etype, label))
                found.add(key)
        nodes_by_paper[pmid] = found
        for key in found:
            papers_by_node[key].add(pmid)

    def rank(key: str) -> tuple[int, str]:
        return (-len(papers_by_node[key]), labels[key][1].lower())

    candidates = sorted(papers_by_node, key=rank)
    non_species = [k for k in candidates if labels[k][0] != "Species"]
    chosen = non_species if len(non_species) >= 3 else candidates
    kept = set(chosen[:MAX_NODES])

    edges: dict[tuple[str, str], set[str]] = defaultdict(set)
    for pmid, found in nodes_by_paper.items():
        for a, b in combinations(sorted(found & kept), 2):
            edges[(a, b)].add(pmid)
    top_edges = sorted(edges.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:MAX_EDGES]

    return {
        "nodes": [
            {
                "id": k,
                "label": labels[k][1],
                "type": labels[k][0],
                "count": len(papers_by_node[k]),
                "pmids": sorted(papers_by_node[k]),
            }
            for k in sorted(kept, key=rank)
        ],
        "edges": [
            {"source": a, "target": b, "weight": len(p), "pmids": sorted(p)}
            for (a, b), p in top_edges
        ],
    }
