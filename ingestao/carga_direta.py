"""Carga direta JSONL -> Elasticsearch, sem Kafka.

Serve para testar busca/API em máquina com pouca memória. O pipeline oficial
(producer -> Kafka -> consumer) continua sendo o caminho de ingestão do projeto.
Mesmas validações e mesmo _id determinístico: rodar duas vezes não duplica.
Uso: python -m ingestao.carga_direta
"""
import time

from elasticsearch import Elasticsearch, helpers

from comum.config import ES_INDICE, ES_URL, RAIZ
from comum.documento import para_indice, validar


def acoes():
    invalidos = 0
    for f in sorted((RAIZ / "data" / "questoes").glob("*.jsonl")):
        for linha in f.read_text(encoding="utf-8").splitlines():
            if not linha.strip():
                continue
            doc, motivo = validar(linha)
            if motivo:
                invalidos += 1
                continue
            _id, corpo = para_indice(doc)
            yield {"_index": ES_INDICE, "_id": _id, "_source": corpo}
    print(f"inválidos descartados: {invalidos}")


def main():
    es = Elasticsearch(ES_URL, request_timeout=120, retry_on_timeout=True, max_retries=5)
    t0 = time.perf_counter()
    ok, erros = helpers.bulk(es, acoes(), chunk_size=100, raise_on_error=False, request_timeout=120)
    dt = time.perf_counter() - t0
    es.indices.refresh(index=ES_INDICE)
    print(f"indexados: {ok} | erros: {len(erros)} | {dt:.1f}s | {ok / dt:.0f} docs/s")


if __name__ == "__main__":
    main()
