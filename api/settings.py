"""Configuração da API (tudo vem do ambiente; nada de segredo no código)."""
import os

from comum.config import ES_INDICE, ES_URL  # noqa: F401  (reexportados)

REDIS_URL = os.environ.get("REDIS_URL", "")
REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", "")

CACHE_TTL = int(os.environ.get("CACHE_TTL", "300"))      # segundos
SESSAO_TTL = int(os.environ.get("SESSAO_TTL", "3600"))   # segundos
TAMANHO_MAX = 50

# Autenticação: se LDAP_URL estiver definido, o login vai ao servidor LDAP;
# caso contrário usa usuários locais de desenvolvimento (DEV_USERS="u:senha:perfil,...").
LDAP_URL = os.environ.get("LDAP_URL", "")
LDAP_BASE = os.environ.get("LDAP_BASE", "dc=enade,dc=local")
LDAP_USER_DN = os.environ.get("LDAP_USER_DN", "uid={usuario},ou=pessoas," + LDAP_BASE)
LDAP_GRUPOS_DN = os.environ.get("LDAP_GRUPOS_DN", "ou=grupos," + LDAP_BASE)
DEV_USERS = os.environ.get("DEV_USERS", "")
