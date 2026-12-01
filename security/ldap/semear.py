"""Cria a árvore LDAP do projeto: ou=pessoas, ou=grupos, usuários e os grupos de perfil.

Árvore:  dc=enade,dc=local
           ├─ ou=pessoas  → uid=<usuario>
           └─ ou=grupos   → cn=professores, cn=estudantes (groupOfNames, atributo member)
Usuários vêm de DEV_USERS ("usuario:senha:perfil,...") no .env; nenhuma senha fica no repositório.
Uso: python -m security.ldap.semear [--url ldap://127.0.0.1:389]
"""
import argparse
import os

from ldap3 import Connection, Server

BASE = os.environ.get("LDAP_BASE", "dc=enade,dc=local")
GRUPOS = {"professor": "professores", "estudante": "estudantes"}


def carregar_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def ok(conn, rotulo):
    r = conn.result
    if r["result"] in (0, 68):  # 68 = já existe
        print(("ok     " if r["result"] == 0 else "existe ") + rotulo)
    else:
        print("FALHOU ", rotulo, "->", r["description"], r["message"])


def main():
    carregar_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ldap://127.0.0.1:389")
    a = ap.parse_args()
    admin_dn = f"cn=admin,{BASE}"
    conn = Connection(Server(a.url), user=admin_dn, password=os.environ["LDAP_ADMIN_PASSWORD"],
                      auto_bind=True)
    for ou in ("pessoas", "grupos"):
        conn.add(f"ou={ou},{BASE}", ["organizationalUnit"], {"ou": ou})
        ok(conn, f"ou={ou}")
    membros = {p: [] for p in GRUPOS}
    for item in filter(None, os.environ.get("DEV_USERS", "").split(",")):
        usuario, senha, perfil = item.strip().split(":")
        dn = f"uid={usuario},ou=pessoas,{BASE}"
        conn.add(dn, ["inetOrgPerson"], {"uid": usuario, "cn": usuario, "sn": usuario,
                                         "userPassword": senha})
        ok(conn, dn)
        membros[perfil].append(dn)
        print("usuário:", dn, "→", perfil)
    for perfil, grupo in GRUPOS.items():
        dns = membros[perfil] or [admin_dn]  # groupOfNames exige ao menos um member
        conn.add(f"cn={grupo},ou=grupos,{BASE}", ["groupOfNames"], {"cn": grupo, "member": dns})
        ok(conn, f"grupo {grupo}")
        for dn in dns:
            conn.modify(f"cn={grupo},ou=grupos,{BASE}", {"member": [("MODIFY_ADD", [dn])]})
    print("árvore LDAP pronta em", BASE)


if __name__ == "__main__":
    main()
