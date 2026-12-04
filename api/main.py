"""API REST da plataforma de busca ENADE (FastAPI).

Documentação interativa (OpenAPI/Swagger): /docs   ·   esquema: /openapi.json
"""
import logging
import time
from typing import Optional

import redis
from elasticsearch import Elasticsearch, NotFoundError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel

from . import auth, busca, settings
from .cache import Cache
from .exportar import para_pdf

log = logging.getLogger("api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class Credenciais(BaseModel):
    usuario: str
    senha: str


class ItemCarrinho(BaseModel):
    questao_id: str


def _redis_padrao():
    if settings.REDIS_URL:
        return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    return redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT,
                       password=settings.REDIS_PASSWORD or None, decode_responses=True)


def criar_app(es=None, r=None) -> FastAPI:
    es = es or Elasticsearch(settings.ES_URL, request_timeout=60, retry_on_timeout=True, max_retries=2)
    r = r or _redis_padrao()
    cache = Cache(r)
    indice = settings.ES_INDICE

    app = FastAPI(
        title="ENADE Search API",
        version="1.0.0",
        description="Busca full-text em português, filtros, agregações, cache, carrinho e "
                    "exportação sobre o acervo de provas do ENADE. Perfis: estudante e professor.",
        openapi_tags=[{"name": "auth"}, {"name": "busca"}, {"name": "carrinho"},
                      {"name": "professor"}, {"name": "operacao"}],
    )

    # ---------- observabilidade ----------
    @app.middleware("http")
    async def medir(request: Request, call_next):
        t0 = time.perf_counter()
        resp = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        resp.headers["X-Tempo-ms"] = f"{ms:.1f}"
        log.info("%s %s -> %s %.1fms", request.method, request.url.path, resp.status_code, ms)
        return resp

    # ---------- autenticação / autorização ----------
    def usuario_atual(request: Request) -> dict:
        h = request.headers.get("Authorization", "")
        if not h.startswith("Bearer "):
            raise HTTPException(401, "Token ausente. Faça login em /auth/login.",
                                headers={"WWW-Authenticate": "Bearer"})
        sessao = auth.ler_sessao(r, h[7:])
        if not sessao:
            raise HTTPException(401, "Sessão inválida ou expirada.",
                                headers={"WWW-Authenticate": "Bearer"})
        sessao["token"] = h[7:]
        return sessao

    def so_professor(u: dict = Depends(usuario_atual)) -> dict:
        if u["perfil"] != "professor":
            raise HTTPException(403, "Acesso restrito ao perfil professor.")
        return u

    @app.post("/auth/login", tags=["auth"])
    def login(c: Credenciais):
        perfil = auth.autenticar(c.usuario, c.senha)
        if not perfil:
            raise HTTPException(401, "Usuário ou senha inválidos.")
        token = auth.criar_sessao(r, c.usuario, perfil)
        return {"token": token, "usuario": c.usuario, "perfil": perfil,
                "expira_em_s": settings.SESSAO_TTL}

    @app.post("/auth/logout", status_code=204, tags=["auth"])
    def logout(u: dict = Depends(usuario_atual)):
        auth.encerrar_sessao(r, u["token"])
        return Response(status_code=204)

    @app.get("/auth/eu", tags=["auth"])
    def eu(u: dict = Depends(usuario_atual)):
        return {"usuario": u["usuario"], "perfil": u["perfil"]}

    # ---------- busca ----------
    def _buscar(params: dict):
        chave = dict(params)
        em_cache = cache.obter("busca", chave)
        if em_cache is not None:
            return em_cache, True
        f = busca.filtros(params["curso"], params["ano"], params["tipo_questao"],
                          params["competencia"], params["tipo_prova"], params["grau"])
        corpo = busca.corpo_busca(params["q"], f, params["pagina"], params["tamanho"])
        resp = es.search(index=indice, body=corpo)
        dado = busca.interpretar(resp, params["pagina"], params["tamanho"])
        cache.guardar("busca", chave, dado)
        return dado, False

    @app.get("/questoes", tags=["busca"], summary="Busca full-text com filtros, paginação e highlight")
    def buscar(response: Response,
               q: Optional[str] = Query(None, description="Texto livre (stemming + sinônimos)"),
               curso: Optional[str] = None, ano: Optional[int] = None,
               tipo_questao: Optional[str] = Query(None, description="objetiva | discursiva"),
               competencia: Optional[str] = None, tipo_prova: Optional[str] = Query(None, description="FG | CE"),
               grau: Optional[str] = None,
               pagina: int = Query(1, ge=1), tamanho: int = Query(10, ge=1, le=settings.TAMANHO_MAX),
               u: dict = Depends(usuario_atual)):
        params = dict(q=(q or "").strip() or None, curso=curso, ano=ano, tipo_questao=tipo_questao,
                      competencia=competencia, tipo_prova=tipo_prova, grau=grau,
                      pagina=pagina, tamanho=tamanho)
        dado, hit = _buscar(params)
        response.headers["X-Cache"] = "HIT" if hit else "MISS"
        if u["perfil"] != "professor":
            dado = {**dado, "itens": [busca.sem_restritos(i) for i in dado["itens"]]}
        return dado

    @app.get("/questoes/{questao_id}", tags=["busca"])
    def obter(questao_id: str, u: dict = Depends(usuario_atual)):
        try:
            d = es.get(index=indice, id=questao_id)
        except NotFoundError:
            raise HTTPException(404, "Questão não encontrada.")
        item = {"id": d["_id"], **d["_source"]}
        return item if u["perfil"] == "professor" else busca.sem_restritos(item)

    # ---------- agregações (painel analítico: professor) ----------
    @app.get("/agregacoes", tags=["professor"],
             summary="Distribuição por curso e histograma de competências por ano")
    def agregacoes(response: Response, curso: Optional[str] = None, tipo_prova: Optional[str] = None,
                   _: dict = Depends(so_professor)):
        params = {"curso": curso, "tipo_prova": tipo_prova}
        dado = cache.obter("agg", params)
        response.headers["X-Cache"] = "HIT" if dado is not None else "MISS"
        if dado is None:
            f = busca.filtros(curso=curso, tipo_prova=tipo_prova)
            dado = busca.interpretar_agregacoes(es.search(index=indice, body=busca.corpo_agregacoes(f)))
            cache.guardar("agg", params, dado)
        return dado

    # ---------- carrinho (sessão no Redis) ----------
    def _chave_carrinho(u):
        return f"carrinho:{u['usuario']}"

    @app.get("/carrinho", tags=["carrinho"])
    def ver_carrinho(u: dict = Depends(usuario_atual)):
        ids = sorted(r.smembers(_chave_carrinho(u)))
        return {"total": len(ids), "questoes": ids}

    @app.put("/carrinho", status_code=201, tags=["carrinho"])
    def adicionar(item: ItemCarrinho, u: dict = Depends(usuario_atual)):
        if not es.exists(index=indice, id=item.questao_id):
            raise HTTPException(404, "Questão não encontrada.")
        k = _chave_carrinho(u)
        r.sadd(k, item.questao_id)
        r.expire(k, settings.SESSAO_TTL)
        return {"total": r.scard(k)}

    @app.delete("/carrinho/{questao_id}", tags=["carrinho"])
    def remover(questao_id: str, u: dict = Depends(usuario_atual)):
        if not r.srem(_chave_carrinho(u), questao_id):
            raise HTTPException(404, "Questão não está no carrinho.")
        return {"total": r.scard(_chave_carrinho(u))}

    @app.delete("/carrinho", status_code=204, tags=["carrinho"])
    def limpar(u: dict = Depends(usuario_atual)):
        r.delete(_chave_carrinho(u))
        return Response(status_code=204)

    # ---------- exportação (professor) ----------
    @app.get("/carrinho/exportar", tags=["professor"],
             summary="Exporta o carrinho em JSON ou PDF (professor)")
    def exportar(formato: str = Query("json", pattern="^(json|pdf)$"),
                 com_gabarito: bool = False, u: dict = Depends(so_professor)):
        ids = sorted(r.smembers(_chave_carrinho(u)))
        if not ids:
            raise HTTPException(409, "O carrinho está vazio.")
        docs = es.mget(index=indice, ids=ids)["docs"]
        questoes = [{"id": d["_id"], **d["_source"]} for d in docs if d.get("found")]
        if not com_gabarito:
            questoes = [busca.sem_restritos(q) for q in questoes]
        if formato == "pdf":
            pdf = para_pdf(questoes, com_gabarito=com_gabarito)
            return Response(pdf, media_type="application/pdf",
                            headers={"Content-Disposition": 'attachment; filename="simulado.pdf"'})
        return JSONResponse({"total": len(questoes), "questoes": questoes},
                            headers={"Content-Disposition": 'attachment; filename="simulado.json"'})

    # ---------- operação ----------
    @app.get("/saude", tags=["operacao"], summary="Health check (ES + Redis)")
    def saude(response: Response):
        estado = {}
        for nome, teste in (("elasticsearch", lambda: es.ping()), ("redis", lambda: r.ping())):
            try:
                estado[nome] = "ok" if teste() else "falha"
            except Exception as e:  # noqa: BLE001
                estado[nome] = f"falha: {type(e).__name__}"
        ok = all(v == "ok" for v in estado.values())
        response.status_code = 200 if ok else 503
        return {"status": "ok" if ok else "degradado", **estado}

    @app.get("/metricas", tags=["operacao"], summary="Hit rate do cache e tamanho do índice")
    def metricas(_: dict = Depends(so_professor)):
        try:
            docs = es.count(index=indice)["count"]
        except Exception:  # noqa: BLE001
            docs = None
        return {"cache": cache.estatisticas(), "documentos_indexados": docs}

    @app.post("/cache/invalidar", tags=["professor"],
              summary="Invalida o cache (chamar após nova ingestão)")
    def invalidar(_: dict = Depends(so_professor)):
        return {"versao": cache.invalidar()}

    @app.post("/cache/zerar-contadores", tags=["operacao"], status_code=204)
    def zerar(_: dict = Depends(so_professor)):
        cache.zerar_contadores()
        return Response(status_code=204)

    web = Path(__file__).resolve().parents[1] / "web"
    if (web / "index.html").exists():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


def app_padrao() -> FastAPI:
    return criar_app()
