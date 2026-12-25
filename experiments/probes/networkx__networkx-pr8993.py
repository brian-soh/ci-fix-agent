import json, signal
import networkx as nx
class Hang(BaseException): pass
def stop(*_): raise Hang
signal.signal(signal.SIGALRM, stop)
out = {}
base = [(0, 1), (1, 2), (2, 3)]
graphs = {"issue": base + [(0, 0), (3, 3)], "three loops": base + [(0, 0), (1, 1), (3, 3)], "one loop": base + [(0, 0)], "no loops": base + [(3, 4), (4, 5)],
          "loops and cycle": base + [(3, 0), (0, 0), (2, 2)], "only loops": [(0, 0), (1, 1), (2, 2), (3, 3)], "wheel": list(nx.wheel_graph(6).edges) + [(0, 0), (4, 4)]}
def check(name, make, call):
    bad = {"degrees": 0, "edges": 0, "connected": 0}; ended = {}
    for seed in range(25):
        G = make(); deg, m, con = dict(G.degree()), G.number_of_edges(), nx.is_connected(G)
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        try: call(G, seed); how = "ok"
        except Hang: how = "HANG"
        except nx.NetworkXException as e: how = type(e).__name__
        except Exception as e: how = "CRASH " + type(e).__name__
        signal.setitimer(signal.ITIMER_REAL, 0)
        ended[how] = ended.get(how, 0) + 1
        if how == "HANG": break
        bad["degrees"] += dict(G.degree()) != deg; bad["edges"] += G.number_of_edges() != m
        bad["connected"] += "connected" in name and con and not nx.is_connected(G)
    out[name + " broken"] = bad
    out[name + " endings"] = sorted(ended)
    out[name + " mostly works"] = ended.get("ok", 0) > 5
for gname, edges in graphs.items():
    for cls in (nx.Graph, nx.MultiGraph):
        def make(): return cls(edges)
        for n in (1, 3):
            check(f"double {gname} {cls.__name__} {n}", make, lambda G, s: nx.double_edge_swap(G, nswap=n, max_tries=300, seed=s))
            if nx.is_connected(make()):
                for w in (0, 3):
                    check(f"connected {gname} {cls.__name__} {n} w{w}", make, lambda G, s: nx.connected_double_edge_swap(G, nswap=n, _window_threshold=w, seed=s))
for s in (7, 23):  # the seeded result of ordinary graphs should not move
    G = nx.path_graph(8); nx.double_edge_swap(G, nswap=2, seed=s); out[f"seeded path {s}"] = sorted(map(sorted, G.edges))
    G = nx.cycle_graph(8); nx.connected_double_edge_swap(G, nswap=2, seed=s); out[f"seeded cycle {s}"] = sorted(map(sorted, G.edges))
try:
    D = nx.DiGraph([(0, 0), (0, 1), (1, 2), (2, 3), (3, 3), (3, 0)]); d = dict(D.degree()); nx.directed_edge_swap(D, nswap=1, max_tries=500, seed=1); out["directed"] = dict(D.degree()) == d
except Exception as e: out["directed"] = type(e).__name__
print("@@PROBE@@" + json.dumps(out))
