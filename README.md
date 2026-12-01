# Plataforma de busca sobre provas do ENADE

Trabalho prático de Big Data (UniCatólica · Sistemas de Informação · Prof. Me. Décio Aguiar).
Pipeline: **PDFs → extração → Kafka → Elasticsearch → API/Redis → cliente web**, com login por **LDAP**
e dois perfis (estudante e professor).

```
PDFs INEP → extração (pdfplumber) → Kafka (3 partições, DLQ) → Elasticsearch (pt-BR + sinônimos)
                                                              ↓
                      cliente web ← API FastAPI ← Redis (cache, sessão, carrinho) ; OpenLDAP (perfis)
```

## Requisitos
- Docker Desktop (recomendado ≥ 6 GB de RAM livres para tudo; em máquina com ~4 GB use o modo enxuto abaixo)
- Python 3.12+ (só para rodar os scripts fora do Docker)

## Subir tudo (`docker compose up`)
```bash
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# edite o .env e troque TODAS as senhas "troque_me"
docker compose up -d --build  # kafka, elasticsearch, redis, ldap, api
docker compose ps             # aguarde "healthy" (o Elasticsearch leva 1-2 min)
```
Kibana e Redis Insight são opcionais: `docker compose --profile ferramentas up -d`.

**Máquina com pouca memória (~4 GB):** `.\scripts\preparar_docker_notebook.ps1` ajusta o WSL2 e sobe só
Elasticsearch e Redis; use `python -m ingestao.carga_direta` no lugar do Kafka.

## Carregar os dados
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
export ES_URL=http://127.0.0.1:9200 KAFKA_BOOTSTRAP=127.0.0.1:29092   # PowerShell: $env:ES_URL=...

python -m infra.elasticsearch.criar_indice     # mapping e analisadores
python -m ingestao.producer.criar_topicos      # questoes (3 partições) e questoes.erros
python -m ingestao.producer.producer           # publica os JSONL no Kafka
python -m consumer.consumer --sair-ocioso 20   # indexa no Elasticsearch
python -m ingestao.verificar_indexacao         # deve imprimir: OK: sem perda e sem duplicata
```
Os JSONL (`data/questoes/`) vêm da extração: `python ingestao/extracao/extrair.py` sobre os PDFs baixados
por `python ingestao/coleta/coletar.py` (os PDFs não são versionados).

## Usar
- Cliente web: http://localhost:8000 · API (Swagger): http://localhost:8000/docs
- Usuários: criados no LDAP por `python -m security.ldap.semear` a partir de `DEV_USERS` no `.env`
  (para a API usar o LDAP, defina `LDAP_URL=ldap://ldap:389`).
- Perfil **estudante**: busca sem gabarito. Perfil **professor**: gabarito, painel, exportação PDF/JSON, métricas.
  Rota restrita acessada por estudante responde **403**.

## Experimentos (resultados em `data/medicoes/`)
```bash
python scripts/experimento_falha.py      # derruba consumidor e Elasticsearch; confere perda e duplicata
python scripts/teste_carga.py --usuario prof --senha <senha> --clientes 4   # p50/p95/p99, hit rate
```

## Testes
```bash
python -m pytest tests     # API e LDAP simulados; não precisa de Docker
```

## Segurança
Nenhuma credencial é versionada: `.env`, chaves e `keytabs` estão no `.gitignore`; use `.env.example` como modelo.

## Estrutura
`ingestao/` coleta, extração, produtor · `consumer/` consumidor Kafka→ES · `infra/` índice ·
`api/` FastAPI, cache, auth · `web/` cliente · `security/` LDAP · `scripts/` experimentos · `docs/` · `relatorio/`
