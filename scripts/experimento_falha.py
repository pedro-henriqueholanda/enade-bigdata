"""Experimento de falha (RF09, RF10, RNF04): prova que não há perda nem duplicata.

Cenários, todos sobre um tópico novo e um índice recriado:
  1. consumidor morto à força (kill) no meio da carga e religado -> retoma do offset commitado;
  2. Elasticsearch derrubado no meio da carga e religado -> consumidor espera e retoma;
  3. republicação de todos os documentos -> índice não muda (idempotência).
Requer Kafka, Elasticsearch e Docker rodando. Uso: python scripts/experimento_falha.py
Saída: data/medicoes/experimento_falha.json (linha do tempo e contagens para o relatório).
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parents[1]
ES = os.environ.get("ES_URL", "http://127.0.0.1:9200")
INDICE = os.environ.get("ES_INDICE", "questoes")
T0 = time.time()
linha = []


def log(evento, **dados):
    item = {"t_s": round(time.time() - T0, 1), "evento": evento, **dados}
    linha.append(item)
    print(f"[{item['t_s']:>6}s] {evento} {dados or ''}", flush=True)


def py(*args, **kw):
    return subprocess.Popen([sys.executable, "-m", *args], cwd=RAIZ, env=ENV, **kw)


def passo(*args):
    """Roda um módulo até o fim e aborta o experimento se ele falhar."""
    codigo = py(*args).wait()
    if codigo != 0:
        sys.exit(f"ERRO: 'python -m {' '.join(args)}' terminou com código {codigo}. Experimento abortado.")


def conferir_ambiente():
    try:
        import confluent_kafka  # noqa: F401
        from confluent_kafka.admin import AdminClient
    except ImportError:
        sys.exit('ERRO: confluent-kafka não instalado neste ambiente. Rode: '
                 'pip install --only-binary=:all: "confluent-kafka>=2.6.0"')
    if not es_saudavel():
        sys.exit(f"ERRO: Elasticsearch não responde em {ES}.")
    destino = os.environ.get("KAFKA_BOOTSTRAP", "localhost:29092")
    ultimo = None
    for _ in range(18):  # máquina fraca: o broker pode demorar a responder
        try:
            AdminClient({"bootstrap.servers": destino, "log_level": 0}).list_topics(timeout=5)
            ultimo = None
            break
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(5)
    if ultimo:
        sys.exit(f"ERRO: Kafka não responde em {destino} após 90 s: {ultimo}")
    if subprocess.run(["docker", "ps", "-q", "-f", "name=^elasticsearch$"], capture_output=True,
                      text=True).stdout.strip() == "":
        sys.exit("ERRO: container 'elasticsearch' não está rodando (docker compose up -d).")


def contagem():
    try:
        requests.post(f"{ES}/{INDICE}/_refresh", timeout=10)
        return requests.get(f"{ES}/{INDICE}/_count", timeout=10).json()["count"]
    except Exception:  # noqa: BLE001
        return None


def esperar(cond, limite, passo=1.0):
    fim = time.time() + limite
    while time.time() < fim:
        v = cond()
        if v:
            return v
        time.sleep(passo)
    return None


def unicos():
    ids = set()
    for f in (RAIZ / "data" / "questoes").glob("*.jsonl"):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                ids.add(json.loads(ln)["id"])
    return len(ids)


def es_saudavel():
    try:
        return requests.get(f"{ES}/_cluster/health", timeout=5).json()["status"] in ("green", "yellow")
    except Exception:  # noqa: BLE001
        return False


def main():
    global ENV
    marca = datetime.now().strftime("%H%M%S")
    ENV = {**os.environ, "TOPICO_QUESTOES": f"questoes.exp{marca}", "TOPICO_ERROS": f"questoes.erros.exp{marca}",
           "KAFKA_GRUPO": f"exp-{marca}", "ES_URL": ES, "PYTHONIOENCODING": "utf-8"}
    conferir_ambiente()
    esperado = unicos()
    log("inicio", documentos_unicos=esperado, topico=ENV["TOPICO_QUESTOES"])

    passo("infra.elasticsearch.criar_indice", "--recriar")
    passo("ingestao.producer.criar_topicos")
    passo("ingestao.producer.producer")
    log("producer_terminou")

    # --- cenário 1: kill do consumidor ---
    c = py("consumer.consumer", "--lote", "20", "--atraso-ms", "500", "--sair-ocioso", "60")
    if not esperar(lambda: (contagem() or 0) >= 100, 120):
        c.kill()
        sys.exit("ERRO: consumidor não indexou 100 documentos em 120 s (veja a saída acima).")
    antes = contagem()
    c.kill()  # queda abrupta, sem encerramento limpo
    c.wait()
    log("consumidor_morto", indexados_no_momento=antes)
    time.sleep(3)
    log("apos_queda", indexados=contagem(), observacao="nada é indexado enquanto o consumidor está fora")

    c = py("consumer.consumer", "--lote", "20", "--atraso-ms", "500", "--sair-ocioso", "60")
    log("consumidor_religado")

    # --- cenário 2: Elasticsearch fora do ar ---
    if not esperar(lambda: (contagem() or 0) >= antes + 100, 120):
        c.kill()
        sys.exit("ERRO: consumidor religado não retomou a indexação.")
    subprocess.run(["docker", "stop", "elasticsearch"], capture_output=True)
    parado = time.time()
    log("elasticsearch_parado")
    time.sleep(25)
    subprocess.run(["docker", "start", "elasticsearch"], capture_output=True)
    ok = esperar(es_saudavel, 900, 5)
    log("elasticsearch_de_volta", saudavel=bool(ok), indisponivel_s=round(time.time() - parado))

    c.wait()  # sai sozinho após 60 s sem mensagens
    log("consumidor_terminou", codigo=c.returncode)
    final = contagem()
    extras = 0
    while (final or 0) < esperado and extras < 4:  # máquina lenta: o grupo pode ter reentrado atrasado
        extras += 1
        log("retomada_extra", numero=extras, indexados=final)
        py("consumer.consumer", "--sair-ocioso", "60").wait()
        final = contagem()
    log("resultado_falhas", indexados=final, esperado=esperado, retomadas_extras=extras,
        perdidos=max(esperado - (final or 0), 0), duplicados=max((final or 0) - esperado, 0))

    # --- cenário 3: idempotência ---
    passo("ingestao.producer.producer")
    log("republicado_tudo")
    passo("consumer.consumer", "--sair-ocioso", "20")
    depois = contagem()
    log("resultado_idempotencia", indexados_antes=final, indexados_depois=depois,
        duplicados=(depois or 0) - (final or 0))

    ok_final = final == esperado and depois == esperado
    log("veredito", ok=ok_final)
    saida = RAIZ / "data" / "medicoes"
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "experimento_falha.json").write_text(
        json.dumps({"esperado": esperado, "final": final, "apos_republicar": depois, "ok": ok_final,
                    "linha_do_tempo": linha}, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nOK: sem perda e sem duplicata" if ok_final else "\nFALHOU: veja a linha do tempo acima")


if __name__ == "__main__":
    main()
