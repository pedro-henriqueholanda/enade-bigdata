"""Gera as figuras do relatório a partir das medições reais em data/medicoes/."""
import json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

raiz = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("../data")
saida = Path(__file__).parent / "figs"
d = json.loads((raiz / "medicoes" / "carga_resumo.json").read_text(encoding="utf-8"))
nomes = ["p50", "p95", "p99"]
fig, ax = plt.subplots(figsize=(5.2, 3.0))
x = range(3)
a = ax.bar([i - 0.2 for i in x], [d["sem_cache"][f"{n}_ms"] for n in nomes], 0.4, label="sem cache", color="#8a8f98")
b = ax.bar([i + 0.2 for i in x], [d["com_cache"][f"{n}_ms"] for n in nomes], 0.4, label="com cache", color="#1f5fbf")
for r in list(a) + list(b):
    ax.annotate(f"{r.get_height():.0f}", (r.get_x() + r.get_width() / 2, r.get_height()), ha="center", va="bottom", fontsize=7)
ax.axhline(500, ls="--", lw=0.8, color="#b42318"); ax.text(2.45, 520, "meta sem cache (500 ms)", fontsize=6.5, ha="right", color="#b42318")
ax.axhline(50, ls="--", lw=0.8, color="#0a7a3d"); ax.text(2.45, 54, "meta com cache (50 ms)", fontsize=6.5, ha="right", color="#0a7a3d")
ax.set_xticks(list(x)); ax.set_xticklabels(nomes); ax.set_yscale("log")
ax.set_ylabel("latência da busca (ms, escala log)"); ax.legend(fontsize=8, loc="upper left")
fig.tight_layout(); fig.savefig(saida / "latencia.pdf"); print("ok")
