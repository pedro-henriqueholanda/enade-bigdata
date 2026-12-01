import fakeredis
import pytest
from fastapi.testclient import TestClient

from api import settings
from api.main import criar_app

DOCS = {
    "a1": {"ano": 2017, "curso": "sistemas", "tipo_questao": "objetiva", "numero": 3,
           "enunciado": "Sobre ética profissional", "alternativas": {"A": "x", "B": "y"},
           "gabarito": "B", "anulada": False, "pdf_origem": "p.pdf", "pagina": 4,
           "competencias": [], "objetos_conhecimento": []},
    "b2": {"ano": 2015, "curso": "direito", "tipo_questao": "discursiva", "numero": 1,
           "enunciado": "Moral e deontologia", "alternativas": {},
           "gabarito": None, "anulada": False, "pdf_origem": "q.pdf", "pagina": 2,
           "competencias": [], "objetos_conhecimento": []},
}


class ESFalso:
    def __init__(self):
        self.buscas = 0

    def ping(self):
        return True

    def search(self, index, body):
        self.buscas += 1
        if "aggs" in body:
            return {"hits": {"total": {"value": 2}}, "aggregations": {
                "por_curso": {"buckets": [{"key": "direito", "doc_count": 1}]},
                "por_ano": {"buckets": [{"key": 2015, "doc_count": 1}]},
                "por_tipo_questao": {"buckets": []},
                "competencias_por_ano": {"buckets": [
                    {"key": 2015.0, "doc_count": 1, "competencia": {"buckets": []}}]}}}
        hits = [{"_id": k, "_score": 1.0, "_source": v,
                 "highlight": {"enunciado": ["<mark>ética</mark>"]}} for k, v in DOCS.items()]
        return {"hits": {"total": {"value": len(hits)}, "hits": hits}}

    def get(self, index, id):
        from elasticsearch import NotFoundError
        if id not in DOCS:
            raise NotFoundError("nf", meta=None, body={})
        return {"_id": id, "_source": DOCS[id]}

    def exists(self, index, id):
        return id in DOCS

    def mget(self, index, ids):
        return {"docs": [{"_id": i, "found": i in DOCS, "_source": DOCS.get(i)} for i in ids]}

    def count(self, index):
        return {"count": len(DOCS)}


@pytest.fixture()
def ctx(monkeypatch):
    monkeypatch.setattr(settings, "DEV_USERS", "aluno:123:estudante,prof:456:professor")
    monkeypatch.setattr(settings, "LDAP_URL", "")
    es = ESFalso()
    c = TestClient(criar_app(es=es, r=fakeredis.FakeRedis(decode_responses=True)))
    return c, es


def _login(c, u, s):
    t = c.post("/auth/login", json={"usuario": u, "senha": s}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_login_invalido_401(ctx):
    c, _ = ctx
    assert c.post("/auth/login", json={"usuario": "aluno", "senha": "errada"}).status_code == 401


def test_sem_token_401(ctx):
    c, _ = ctx
    assert c.get("/questoes").status_code == 401


def test_estudante_nao_ve_gabarito_professor_ve(ctx):
    c, _ = ctx
    est = c.get("/questoes?q=etica", headers=_login(c, "aluno", "123")).json()
    assert all("gabarito" not in i for i in est["itens"])
    prof = c.get("/questoes?q=etica", headers=_login(c, "prof", "456")).json()
    assert {i["gabarito"] for i in prof["itens"]} == {"B", None}


def test_estudante_403_em_rotas_restritas(ctx):
    c, _ = ctx
    h = _login(c, "aluno", "123")
    assert c.get("/agregacoes", headers=h).status_code == 403
    assert c.get("/carrinho/exportar", headers=h).status_code == 403
    assert c.post("/cache/invalidar", headers=h).status_code == 403
    assert c.get("/agregacoes", headers=_login(c, "prof", "456")).status_code == 200


def test_cache_hit_e_invalidacao(ctx):
    c, es = ctx
    h = _login(c, "aluno", "123")
    assert c.get("/questoes?q=etica", headers=h).headers["X-Cache"] == "MISS"
    assert c.get("/questoes?q=etica", headers=h).headers["X-Cache"] == "HIT"
    assert es.buscas == 1
    hp = _login(c, "prof", "456")
    c.post("/cache/invalidar", headers=hp)
    assert c.get("/questoes?q=etica", headers=h).headers["X-Cache"] == "MISS"
    st = c.get("/metricas", headers=hp).json()["cache"]
    assert st["hits"] == 1 and st["misses"] == 2


def test_carrinho_e_exportacao(ctx):
    c, _ = ctx
    hp = _login(c, "prof", "456")
    assert c.put("/carrinho", json={"questao_id": "zzz"}, headers=hp).status_code == 404
    assert c.get("/carrinho/exportar", headers=hp).status_code == 409
    assert c.put("/carrinho", json={"questao_id": "a1"}, headers=hp).status_code == 201
    j = c.get("/carrinho/exportar", headers=hp).json()
    assert j["total"] == 1 and "gabarito" not in j["questoes"][0]
    pdf = c.get("/carrinho/exportar?formato=pdf&com_gabarito=true", headers=hp)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert c.delete("/carrinho/a1", headers=hp).status_code == 200
    assert c.delete("/carrinho/a1", headers=hp).status_code == 404


def test_carrinho_isolado_por_usuario(ctx):
    c, _ = ctx
    ha, hp = _login(c, "aluno", "123"), _login(c, "prof", "456")
    c.put("/carrinho", json={"questao_id": "a1"}, headers=ha)
    assert c.get("/carrinho", headers=hp).json()["total"] == 0


def test_obter_404_e_saude(ctx):
    c, _ = ctx
    h = _login(c, "aluno", "123")
    assert c.get("/questoes/nao-existe", headers=h).status_code == 404
    assert c.get("/saude").status_code == 200


def test_validacao_paginacao_422(ctx):
    c, _ = ctx
    h = _login(c, "aluno", "123")
    assert c.get("/questoes?tamanho=500", headers=h).status_code == 422


def test_login_ldap_perfil_pelo_grupo(monkeypatch):
    """Usa o servidor LDAP simulado do ldap3 (MOCK_SYNC) para testar bind + grupo."""
    from ldap3 import MOCK_SYNC, Connection, Server
    from api import auth

    base = "dc=enade,dc=local"
    srv = Server("fake")
    c = Connection(srv, user="cn=admin," + base, password="x", client_strategy=MOCK_SYNC)
    for dn, attrs in {
        "cn=admin," + base: {"cn": "admin", "userPassword": "x", "objectClass": "inetOrgPerson"},
        "uid=prof,ou=pessoas," + base: {"uid": "prof", "userPassword": "p1", "objectClass": "inetOrgPerson"},
        "uid=ana,ou=pessoas," + base: {"uid": "ana", "userPassword": "a1", "objectClass": "inetOrgPerson"},
        "uid=sem,ou=pessoas," + base: {"uid": "sem", "userPassword": "s1", "objectClass": "inetOrgPerson"},
        "cn=professores,ou=grupos," + base: {"member": ["uid=prof,ou=pessoas," + base], "objectClass": "groupOfNames"},
        "cn=estudantes,ou=grupos," + base: {"member": ["uid=ana,ou=pessoas," + base], "objectClass": "groupOfNames"},
    }.items():
        c.strategy.add_entry(dn, attrs)
    c.bind()

    def conexao(dn, senha):
        return Connection(srv, user=dn, password=senha, client_strategy=MOCK_SYNC)

    # o MOCK_SYNC só conhece as entradas do servidor criado acima
    monkeypatch.setattr(settings, "LDAP_URL", "ldap://fake")
    monkeypatch.setattr(auth, "_conexao", lambda dn, senha: _com_entradas(conexao, c, dn, senha))
    monkeypatch.setattr(auth, "_conexao_servico", lambda: _servico(srv, c))
    assert auth.autenticar("prof", "p1") == "professor"
    assert auth.autenticar("ana", "a1") == "estudante"
    assert auth.autenticar("ana", "errada") is None
    assert auth.autenticar("sem", "s1") is None          # autenticou mas não está em grupo
    assert auth.autenticar("", "") is None
    assert auth.autenticar("prof,ou=x", "p1") is None


def _com_entradas(conexao, base_conn, dn, senha):
    conn = conexao(dn, senha)
    conn.strategy.entries = base_conn.strategy.entries  # compartilha o "banco" simulado
    return conn


def _servico(srv, base_conn):
    from ldap3 import MOCK_SYNC, Connection
    conn = Connection(srv, user="cn=admin,dc=enade,dc=local", password="x", client_strategy=MOCK_SYNC)
    conn.strategy.entries = base_conn.strategy.entries
    return conn
