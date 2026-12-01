"""Guia a validação manual da amostra de 50 questões (RNF03).

Para cada questão da amostra mostra o que foi extraído e onde está no PDF; você abre o PDF na
página indicada, compara e responde s (correto) ou n (errado) para três critérios:
  1. segmentação: começo e fim da questão e texto-base estão corretos?
  2. alternativas: A–E completas e sem texto trocado ou cortado?
  3. gabarito: a letra confere com o PDF de gabarito (ou 'anulada' confere)? (discursiva: Enter = não se aplica)
Grava em data/amostra_validacao.csv a cada resposta; pode parar com 'q' e continuar depois.
Uso: python -m ingestao.extracao.conferir_amostra
"""
import csv
import json

from comum.config import RAIZ

CSV = RAIZ / "data" / "amostra_validacao.csv"
COLS = ["segmentacao_ok", "alternativas_ok", "gabarito_ok"]


def carregar_questoes():
    por_id = {}
    for f in (RAIZ / "data" / "questoes").glob("*.jsonl"):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                d = json.loads(ln)
                por_id[d["id"]] = d
    return por_id


def perguntar(rotulo, aceita_vazio=False):
    while True:
        r = input(f"  {rotulo} [s/n{'/Enter=n.a.' if aceita_vazio else ''}/q]: ").strip().lower()
        if r == "q":
            raise KeyboardInterrupt
        if r in ("s", "n"):
            return "1" if r == "s" else "0"
        if r == "" and aceita_vazio:
            return ""


def salvar(linhas, campos):
    with open(CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader()
        w.writerows(linhas)


def resumo(linhas):
    feitas = [r for r in linhas if r["segmentacao_ok"] != ""]
    print(f"\nValidadas: {len(feitas)} de {len(linhas)}")
    for c in COLS:
        v = [r[c] for r in feitas if r[c] != ""]
        if v:
            print(f"  {c}: {sum(map(int, v))}/{len(v)} = {100 * sum(map(int, v)) / len(v):.1f}%")


def main():
    questoes = carregar_questoes()
    with open(CSV, encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f, delimiter=";")
        campos = leitor.fieldnames
        linhas = list(leitor)
    pend = [r for r in linhas if r["segmentacao_ok"] == ""]
    print(f"{len(pend)} questões a validar. Abra o PDF na página indicada em cada uma. 'q' sai e salva.\n")
    try:
        for n, r in enumerate(pend, 1):
            q = questoes.get(r["id"])
            if not q:
                print("id não encontrado:", r["id"])
                continue
            print("=" * 78)
            print(f"[{n}/{len(pend)}] {q['ano']} · {q['curso']} · Q{q['numero']} · {q['tipo_questao']}")
            print(f"PDF: {r['pdf_origem']}  | página {r['pagina']}")
            if q.get("texto_base"):
                print("\nTEXTO-BASE:\n", q["texto_base"][:700])
            print("\nENUNCIADO:\n", (q.get("enunciado") or "")[:900])
            for letra, txt in (q.get("alternativas") or {}).items():
                print(f"  ({letra}) {txt[:300]}")
            print("\nGABARITO extraído:", q.get("gabarito"), "| anulada:", q.get("anulada"))
            r["segmentacao_ok"] = perguntar("1 segmentação correta?")
            r["alternativas_ok"] = perguntar("2 alternativas corretas?", aceita_vazio=q["tipo_questao"] == "discursiva")
            r["gabarito_ok"] = perguntar("3 gabarito correto?", aceita_vazio=q["tipo_questao"] == "discursiva")
            r["obs"] = input("  observação (opcional): ").strip()
            salvar(linhas, campos)
    except (KeyboardInterrupt, EOFError):
        print("\nInterrompido; progresso salvo.")
    salvar(linhas, campos)
    resumo(linhas)


if __name__ == "__main__":
    main()
