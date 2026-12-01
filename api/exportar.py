"""Exportação da lista de questões (JSON ou PDF) para montagem de simulados."""
import re

from fpdf import FPDF

_TAGS = re.compile(r"<[^>]+>")


def _l1(texto) -> str:
    """fpdf2 com fonte padrão aceita latin-1 (cobre o português); troca o resto por '?'."""
    texto = _TAGS.sub("", str(texto or ""))
    return texto.encode("latin-1", "replace").decode("latin-1")


def para_pdf(questoes: list, titulo="Simulado ENADE", com_gabarito=False) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _l1(titulo), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 6, _l1(f"{len(questoes)} questoes"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    for i, q in enumerate(questoes, 1):
        pdf.set_font("Helvetica", "B", 11)
        cab = f"{i}. [{q.get('ano')} - {q.get('curso')} - Q{q.get('numero')}]"
        pdf.multi_cell(0, 6, _l1(cab), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        if q.get("texto_base"):
            pdf.multi_cell(0, 5, _l1(q["texto_base"]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        pdf.multi_cell(0, 5, _l1(q.get("enunciado")), new_x="LMARGIN", new_y="NEXT")
        for letra, txt in (q.get("alternativas") or {}).items():
            pdf.multi_cell(0, 5, _l1(f"  ({letra}) {txt}"), new_x="LMARGIN", new_y="NEXT")
        if com_gabarito and q.get("gabarito"):
            pdf.set_font("Helvetica", "I", 9)
            pdf.multi_cell(0, 5, _l1(f"Gabarito: {q['gabarito']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(0, 4, _l1(f"Fonte: {q.get('pdf_origem')} p.{q.get('pagina')}"),
                       new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    return bytes(pdf.output())
