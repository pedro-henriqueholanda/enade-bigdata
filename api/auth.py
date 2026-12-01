"""Autenticação e perfis.

Perfis: 'estudante' e 'professor'. O perfil vem do grupo LDAP (cn=professores ou
cn=estudantes) quando LDAP_URL está definido; em desenvolvimento, de DEV_USERS.
A sessão é um token opaco guardado no Redis com TTL.
"""
import json
import os
import secrets
from typing import Optional

from . import settings

PERFIS = ("estudante", "professor")


def _dev_users():
    usuarios = {}
    for item in filter(None, (p.strip() for p in settings.DEV_USERS.split(","))):
        partes = item.split(":")
        if len(partes) == 3 and partes[2] in PERFIS:
            usuarios[partes[0]] = (partes[1], partes[2])
    return usuarios


GRUPOS = {"professor": "professores", "estudante": "estudantes"}


def _conexao(dn: str, senha: str):
    from ldap3 import Connection, Server
    return Connection(Server(settings.LDAP_URL), user=dn, password=senha)


def _conexao_servico():
    """Conta de serviço: só ela pode consultar os grupos (o ACL do OpenLDAP esconde-os dos usuários)."""
    senha = os.environ.get("LDAP_ADMIN_PASSWORD", "")
    return _conexao(os.environ.get("LDAP_BIND_DN", "cn=admin," + settings.LDAP_BASE), senha)


def _autenticar_ldap(usuario: str, senha: str) -> Optional[str]:
    if not usuario or not senha:  # bind anônimo não pode valer como login
        return None
    if any(c in usuario for c in ',=+"\\<>;*()'):  # evita injeção no DN
        return None
    dn = settings.LDAP_USER_DN.format(usuario=usuario)
    conn = _conexao(dn, senha)
    try:
        if not conn.bind():
            return None
    finally:
        conn.unbind()
    svc = _conexao_servico()
    try:
        if not svc.bind():
            return None
        for perfil in ("professor", "estudante"):  # professor tem precedência
            grupo = f"cn={GRUPOS[perfil]},{settings.LDAP_GRUPOS_DN}"
            if svc.compare(grupo, "member", dn):
                return perfil
        return None
    finally:
        svc.unbind()


def autenticar(usuario: str, senha: str) -> Optional[str]:
    """Devolve o perfil ou None se as credenciais forem inválidas."""
    if settings.LDAP_URL:
        return _autenticar_ldap(usuario, senha)
    cred = _dev_users().get(usuario)
    if cred and secrets.compare_digest(cred[0], senha):
        return cred[1]
    return None


def criar_sessao(r, usuario: str, perfil: str) -> str:
    token = secrets.token_urlsafe(24)
    r.set(f"sessao:{token}", ex=settings.SESSAO_TTL, value=
            json.dumps({"usuario": usuario, "perfil": perfil}))
    return token


def ler_sessao(r, token: str) -> Optional[dict]:
    bruto = r.get(f"sessao:{token}")
    return json.loads(bruto) if bruto else None


def encerrar_sessao(r, token: str):
    r.delete(f"sessao:{token}")
