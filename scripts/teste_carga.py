"""Teste de carga da API: latência p50/p95/p99 sem cache e com cache, vazão e hit rate (RNF01).

Fase SEM CACHE: o cache é invalidado e cada consulta distinta é feita uma vez (todas MISS).
Fase COM CACHE: as mesmas consultas são repetidas várias vezes (HIT).
Uso: python scripts/teste_carga.py --url http://127.0.0.1:8000 --usuario prof --senha ... [--clientes 8]
Saída: data/medicoes/carga.csv (uma linha por requisição), carga_resumo.json e carga.png (se houver matplotlib).
"""
import argparse
import csv
import itertools
import json
import platform
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

TERMOS = ["ética", "meio ambiente", "banco de dados", "inteligência artificial", "sustentabilidade",
          "democracia", "violência", "corrupção", "tecnologia da informação", "cidadania",
          "responsabilidade social", "redes de computadores", "segurança", "direitos humanos",
          "desenvolvimento", "software", "saúde", "educação", "algoritmo", "constituição"]
ANOS = [None, 2014, 2017, 2019]
TIPOS = [None, "objetiva", "discursiva"]


def consultas(n):
    combos = itertools.product(TERMOS, ANOS, TIPOS)
    out = []
    for q, ano, tipo in combos:
        p = {"q": q, "pagina": 1, "tamanho": 10}
        if ano:
            p["ano"] = ano
        if tipo:
            p["tipo_questao"] = tipo
        out.append(p)
    return out[:n]


def percentil(v, p):
    v = sorted(v)
    k = (len(v) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def rodar(url, headers, params_list, clientes):
    def uma(params):
        t0 = time.perf_counter()
        r = httpx.get(f"{url}/questoes", params=params, headers=headers, timeout=60)
        ms = (time.perf_counter() - t0) * 1000
        srv = float(r.headers.get("X-Tempo-ms", "nan"))
        return ms, r.status_code, r.headers.get("X-Cache", ""), srv
    t0 = time.perf_counter()
    with ThreadPoolExecutor(clientes) as ex:
        res = list(ex.map(uma, params_list))
    return res, time.perf_counter() - t0


def resumo(nome, res, dur):
    lat = [r[0] for r in res]
    srv = [r[3] for r in res if r[3] == r[3]]  # tempo dentro da API (sem rede/Docker/cliente)
    erros = sum(1 for r in res if r[1] != 200)
    return {"fase": nome, "requisicoes": len(res), "erros": erros, "duracao_s": round(dur, 2),
            "req_por_s": round(len(res) / dur, 1), "media_ms": round(statistics.mean(lat), 1),
            "p50_ms": round(percentil(lat, 50), 1), "p95_ms": round(percentil(lat, 95), 1),
            "p99_ms": round(percentil(lat, 99), 1),
            "api_p50_ms": round(percentil(srv, 50), 1) if srv else None,
            "api_p95_ms": round(percentil(srv, 95), 1) if srv else None,
            "api_p99_ms": round(percentil(srv, 99), 1) if srv else None,
            "hits": sum(1 for r in res if r[2] == "HIT"), "misses": sum(1 for r in res if r[2] == "MISS")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--usuario", required=True)
    ap.add_argument("--senha", required=True)
    ap.add_argument("--clientes", type=int, default=8)
    ap.add_argument("--consultas", type=int, default=120)
    ap.add_argument("--repeticoes", type=int, default=5)
    a = ap.parse_args()

    r = httpx.post(f"{a.url}/auth/login", json={"usuario": a.usuario, "senha": a.senha}, timeout=30)
    r.raise_for_status()
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    if r.json()["perfil"] != "professor":
        raise SystemExit("Use um usuário professor (precisa de /cache/invalidar e /metricas).")
    qs = consultas(a.consultas)

    httpx.post(f"{a.url}/cache/invalidar", headers=h)
    httpx.post(f"{a.url}/cache/zerar-contadores", headers=h)
    rodar(a.url, h, qs[:5], 1)                       # aquecimento da JVM/conexões (descartado)
    httpx.post(f"{a.url}/cache/invalidar", headers=h)
    httpx.post(f"{a.url}/cache/zerar-contadores", headers=h)

    sem, dur_s = rodar(a.url, h, qs, a.clientes)
    com, dur_c = rodar(a.url, h, qs * a.repeticoes, a.clientes)
    met = httpx.get(f"{a.url}/metricas", headers=h).json()

    out = Path("data/medicoes")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "carga.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fase", "latencia_ms", "status", "cache", "api_ms"])
        for nome, res in (("sem_cache", sem), ("com_cache", com)):
            w.writerows([[nome, f"{x[0]:.2f}", x[1], x[2], x[3]] for x in res])
    dados = {"maquina": f"{platform.processor() or platform.machine()} · {platform.platform()}",
             "clientes": a.clientes, "sem_cache": resumo("sem_cache", sem, dur_s),
             "com_cache": resumo("com_cache", com, dur_c), "redis_hit_rate": met["cache"]["hit_rate"],
             "documentos_indexados": met["documentos_indexados"]}
    (out / "carga_resumo.json").write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")
    for k in ("sem_cache", "com_cache"):
        print(k, dados[k])
    print("hit rate (Redis):", dados["redis_hit_rate"], "| docs:", dados["documentos_indexados"])

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(5, 3.2))
        nomes = ["p50", "p95", "p99"]
        x = range(3)
        ax.bar([i - 0.2 for i in x], [dados["sem_cache"][f"{n}_ms"] for n in nomes], 0.4, label="sem cache")
        ax.bar([i + 0.2 for i in x], [dados["com_cache"][f"{n}_ms"] for n in nomes], 0.4, label="com cache")
        ax.set_xticks(list(x)); ax.set_xticklabels(nomes)
        ax.set_ylabel("latência (ms)"); ax.set_yscale("log"); ax.legend()
        ax.set_title(f"Latência da busca ({a.clientes} clientes)")
        fig.tight_layout(); fig.savefig(out / "carga.png", dpi=200)
        print("gráfico:", out / "carga.png")
    except ImportError:
        print("matplotlib não instalado: rode 'pip install matplotlib' e repita para gerar o gráfico.")


if __name__ == "__main__":
    main()
