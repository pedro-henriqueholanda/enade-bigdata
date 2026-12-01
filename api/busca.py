"""Montagem das consultas ao Elasticsearch (busca, filtros, highlight, agregações)."""
from typing import Optional

CAMPOS_TEXTO = ["enunciado^3", "texto_base^2", "alternativas.A", "alternativas.B",
                "alternativas.C", "alternativas.D", "alternativas.E"]
CAMPOS_HL = ["enunciado", "texto_base", "alternativas.A", "alternativas.B",
             "alternativas.C", "alternativas.D", "alternativas.E"]

# Campos que o perfil estudante não pode ver.
RESTRITOS_ESTUDANTE = ("gabarito",)


def filtros(curso=None, ano=None, tipo_questao=None, competencia=None,
            tipo_prova=None, grau=None, anulada=None):
    f = []
    if curso:
        f.append({"term": {"curso": curso}})
    if ano:
        f.append({"term": {"ano": ano}})
    if tipo_questao:
        f.append({"term": {"tipo_questao": tipo_questao}})
    if competencia:
        f.append({"term": {"competencias": competencia}})
    if tipo_prova:
        f.append({"term": {"tipo_prova": tipo_prova}})
    if grau:
        f.append({"term": {"grau": grau}})
    if anulada is not None:
        f.append({"term": {"anulada": anulada}})
    return f


def corpo_busca(q: Optional[str], filtro: list, pagina: int, tamanho: int):
    if q and q.strip():
        consulta = {"bool": {
            "must": [{"multi_match": {"query": q, "fields": CAMPOS_TEXTO, "type": "best_fields",
                                       "operator": "or", "minimum_should_match": "60%"}}],
            "filter": filtro}}
    else:
        consulta = {"bool": {"must": [{"match_all": {}}], "filter": filtro}}
    corpo = {
        "query": consulta,
        "from": (pagina - 1) * tamanho,
        "size": tamanho,
        "track_total_hits": True,
        "sort": ["_score", {"ano": "desc"}, {"numero": "asc"}],
    }
    if q and q.strip():
        corpo["highlight"] = {
            "encoder": "html", "pre_tags": ["<mark>"], "post_tags": ["</mark>"],
            "fields": {c: {"fragment_size": 220, "number_of_fragments": 1} for c in CAMPOS_HL},
            "require_field_match": False,
        }
    return corpo


def interpretar(resp, pagina: int, tamanho: int):
    total = resp["hits"]["total"]["value"]
    itens = []
    for h in resp["hits"]["hits"]:
        d = dict(h["_source"])
        d["id"] = h["_id"]
        d["score"] = h.get("_score")
        d["destaque"] = h.get("highlight", {})
        itens.append(d)
    return {"total": total, "pagina": pagina, "tamanho": tamanho,
            "paginas": (total + tamanho - 1) // tamanho if tamanho else 0, "itens": itens}


def sem_restritos(item: dict) -> dict:
    return {k: v for k, v in item.items() if k not in RESTRITOS_ESTUDANTE}


def corpo_agregacoes(filtro: list):
    return {
        "size": 0,
        "query": {"bool": {"filter": filtro}},
        "aggs": {
            "por_curso": {"terms": {"field": "curso", "size": 100}},
            "por_ano": {"terms": {"field": "ano", "size": 50, "order": {"_key": "asc"}}},
            "competencias_por_ano": {
                "histogram": {"field": "ano", "interval": 1, "min_doc_count": 1},
                "aggs": {"competencia": {"terms": {"field": "competencias", "size": 50}}},
            },
            "por_tipo_questao": {"terms": {"field": "tipo_questao", "size": 10}},
        },
    }


def interpretar_agregacoes(resp):
    a = resp["aggregations"]
    kv = lambda ag: [{"chave": b["key"], "total": b["doc_count"]} for b in ag["buckets"]]  # noqa: E731
    return {
        "total": resp["hits"]["total"]["value"],
        "por_curso": kv(a["por_curso"]),
        "por_ano": kv(a["por_ano"]),
        "por_tipo_questao": kv(a["por_tipo_questao"]),
        "competencias_por_ano": [
            {"ano": int(b["key"]), "total": b["doc_count"], "competencias": kv(b["competencia"])}
            for b in a["competencias_por_ano"]["buckets"]
        ],
    }
