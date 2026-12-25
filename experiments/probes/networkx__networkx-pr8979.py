import itertools, json, random, warnings
import networkx as nx
warnings.simplefilter("ignore")
out = {}
def brute(G, pick):
    """Weight of the best spanning arborescence, by trying one in-edge per non-root node."""
    best, nodes = None, list(G)
    for root in nodes:
        choices = [list(G.in_edges(v, data="weight", default=1)) for v in nodes if v != root]
        if not all(choices): continue
        for combo in itertools.product(*choices):
            T = nx.DiGraph(); T.add_nodes_from(nodes); T.add_edges_from((u, v) for u, v, _ in combo)
            if nx.is_arborescence(T):
                w = sum(c[2] for c in combo)
                best = w if best is None else pick(best, w)
    return best
def tell(G, f, pick):
    before = sorted((str(e[:2]), sorted(e[-1].items())) for e in G.edges(data=True))
    try:
        B = f(G)
        w = sum(d.get("weight", 1) for *_, d in B.edges(data=True))
        exact = all(any(d.get("weight", 1) == x.get("weight", 1) for x in ([G.edges[u, v]] if not G.is_multigraph() else G[u][v].values())) for u, v, d in B.edges(data=True))
        r = {"tree": nx.is_arborescence(B), "exact weights": exact, "weight": round(w, 4)}
    except Exception as e: r = {"error": f"{type(e).__name__}: {str(e)[:70]}"}
    r["input kept"] = before == sorted((str(e[:2]), sorted(e[-1].items())) for e in G.edges(data=True))
    if not G.is_multigraph() and 0 < len(G) <= 5:
        b = brute(G, pick); r["best"] = None if b is None else round(b, 4)
        r["right"] = r.get("weight") == r["best"]
    return r
rnd = random.Random(5)
sets = {"int": [1, 2, 3, 10], "wide": [0.4, 1, 10, 1000], "neg": [-10, -1, 0, 5], "same": [3], "zero": [0, 0, 1], "huge": [1e-3, 1, 1e6]}
for kind, ws in sets.items():
    for i in range(14):
        n = rnd.choice([3, 4, 5, 5])
        G = nx.DiGraph(); G.add_nodes_from(range(n))
        for u, v in itertools.permutations(range(n), 2):
            if rnd.random() < 0.45: G.add_edge(u, v, weight=rnd.choice(ws))
        out[f"min {kind} {i}"] = tell(G, nx.minimum_spanning_arborescence, min)
        out[f"max {kind} {i}"] = tell(G, nx.maximum_spanning_arborescence, max)
E = [(0, 1, 1.0), (0, 2, 10.0), (0, 4, 1.0), (1, 4, 10.0), (2, 4, 0.4), (3, 1, 10.0), (4, 0, 1.0)]
G = nx.DiGraph(); G.add_weighted_edges_from(E); out["issue"] = tell(G, nx.minimum_spanning_arborescence, min)
for name, G in {"empty": nx.DiGraph(), "one node": nx.empty_graph(1, nx.DiGraph), "two nodes": nx.empty_graph(2, nx.DiGraph), "no weights": nx.DiGraph([(0, 1), (1, 2), (0, 2)]),
                "multi": nx.MultiDiGraph([(0, 1, {"weight": 3}), (0, 1, {"weight": 1}), (1, 2, {"weight": 9})])}.items():
    for f, pick in ((nx.minimum_spanning_arborescence, min), (nx.maximum_spanning_arborescence, max), (nx.minimal_branching if hasattr(nx, "minimal_branching") else nx.algorithms.tree.branchings.minimal_branching, min)):
        try: out[f"{name} {f.__name__}"] = tell(G.copy(), f, pick)
        except Exception as e: out[f"{name} {f.__name__}"] = type(e).__name__
G = nx.DiGraph(); G.add_weighted_edges_from(E)
try: out["iterator"] = [round(sum(d["weight"] for *_, d in T.edges(data=True)), 4) for T in itertools.islice(nx.ArborescenceIterator(G), 4)]
except Exception as e: out["iterator"] = f"{type(e).__name__}: {e}"
print("@@PROBE@@" + json.dumps(out))
