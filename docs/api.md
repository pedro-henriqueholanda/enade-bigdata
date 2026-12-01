# API REST (FastAPI)

Execução local: `python -m api` (porta 8000) ou `docker compose up -d --build api`.
Documentação interativa: http://localhost:8000/docs · cliente web: http://localhost:8000/

| Método e rota | Perfil | Descrição | Status |
|---|---|---|---|
| POST /auth/login | público | devolve token de sessão (Redis, TTL) | 200 / 401 |
| GET /questoes | estudante, professor | busca full-text, filtros, paginação, highlight; estudante não recebe `gabarito` | 200 / 401 / 422 |
| GET /questoes/{id} | ambos | uma questão | 200 / 404 |
| GET /agregacoes | professor | por curso, por ano, histograma de competências por ano | 200 / 403 |
| GET/PUT/DELETE /carrinho | ambos | lista de questões da sessão (conjunto no Redis) | 200 / 201 / 404 |
| GET /carrinho/exportar | professor | JSON ou PDF do carrinho | 200 / 403 / 409 |
| POST /cache/invalidar | professor | incrementa a versão do cache | 200 / 403 |
| GET /saude | público | health check de ES e Redis | 200 / 503 |
| GET /metricas | professor | hit rate do cache, documentos indexados | 200 / 403 |

## Cache
Chave `cache:<tipo>:v<versao>:<sha1 dos parâmetros>` com TTL (`CACHE_TTL`, 300 s).
Invalidação: `POST /cache/invalidar` troca a versão, descartando todas as entradas; deve ser
chamada após uma nova ingestão. Contadores `cache:hits`/`cache:misses` dão o hit rate.
A resposta guardada contém o gabarito; ele é removido na saída para o perfil estudante.
Cada resposta traz `X-Cache: HIT|MISS` e `X-Tempo-ms`, usados nos testes de carga.

## Perfis
`estudante` e `professor`. Com `LDAP_URL` definido o login faz bind no LDAP e o perfil vem do grupo;
sem ele valem os usuários de `DEV_USERS` (somente desenvolvimento).

## Testes
`python -m pytest tests` (ES simulado e Redis em memória; não precisa de Docker).

## LDAP (login e perfis)
Árvore `dc=enade,dc=local`: `ou=pessoas` (uid=...) e `ou=grupos` (`cn=professores`, `cn=estudantes`, groupOfNames).
O perfil vem do grupo do usuário. Para criar a árvore: `python -m security.ldap.semear` (usuários vêm de `DEV_USERS`
no `.env`, nenhuma senha no repositório). Para a API usar o LDAP defina `LDAP_URL=ldap://ldap:389` no `.env`.
