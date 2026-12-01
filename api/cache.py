"""Cache de buscas no Redis.

- Chave: hash dos parâmetros + versão do cache (cache:versao).
- Expiração: TTL por chave.
- Invalidação: incrementar cache:versao descarta todas as entradas de uma vez
  (as antigas expiram sozinhas pelo TTL). Chamado após nova ingestão.
- Contadores cache:hits / cache:misses alimentam o hit rate.
"""
import hashlib
import json

from . import settings


class Cache:
    def __init__(self, r, ttl=None):
        self.r = r
        self.ttl = ttl or settings.CACHE_TTL

    def _chave(self, prefixo, params):
        versao = self.r.get("cache:versao") or "0"
        h = hashlib.sha1(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()
        return f"cache:{prefixo}:v{versao}:{h}"

    def obter(self, prefixo, params):
        bruto = self.r.get(self._chave(prefixo, params))
        self.r.incr("cache:hits" if bruto else "cache:misses")
        return json.loads(bruto) if bruto else None

    def guardar(self, prefixo, params, valor):
        self.r.set(self._chave(prefixo, params), json.dumps(valor), ex=self.ttl)

    def invalidar(self):
        return int(self.r.incr("cache:versao"))

    def estatisticas(self):
        hits = int(self.r.get("cache:hits") or 0)
        misses = int(self.r.get("cache:misses") or 0)
        total = hits + misses
        return {"hits": hits, "misses": misses,
                "hit_rate": round(hits / total, 4) if total else None,
                "versao": int(self.r.get("cache:versao") or 0), "ttl_s": self.ttl}

    def zerar_contadores(self):
        self.r.delete("cache:hits", "cache:misses")
