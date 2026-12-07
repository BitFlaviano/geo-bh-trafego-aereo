"""Converte ARTIGO_CIENTIFICO.md em DOCX e PDF.

Uso: python 03_scripts/10_exportar_artigo.py
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.shared import Cm, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

RAIZ = Path(__file__).resolve().parents[1]
ORIGEM = RAIZ / "ARTIGO_CIENTIFICO.md"


def analisar(caminho: Path) -> list[tuple]:
    """Parser simples de Markdown para os blocos usados no artigo."""
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    blocos: list[tuple] = []
    i = 0
    while i < len(linhas):
        linha = linhas[i].rstrip()

        if linha.startswith("```"):
            i += 1
            codigo = []
            while i < len(linhas) and not linhas[i].startswith("```"):
                codigo.append(linhas[i])
                i += 1
            blocos.append(("code", "\n".join(codigo)))
            i += 1
            continue

        if linha.startswith("|"):
            tabela = []
            while i < len(linhas) and linhas[i].startswith("|"):
                celulas = [c.strip() for c in linhas[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c or "-") for c in celulas):
                    tabela.append(celulas)
                i += 1
            if tabela:
                blocos.append(("table", tabela))
            continue

        if linha.startswith("### "):
            blocos.append(("h2", linha[4:].strip()))
            i += 1
            continue
        if linha.startswith("## "):
            blocos.append(("h1", linha[3:].strip()))
            i += 1
            continue
        if linha.startswith("# "):
            blocos.append(("title", linha[2:].strip()))
            i += 1
            continue
        if re.fullmatch(r"-{3,}", linha.strip()):
            i += 1
            continue

        if linha.startswith("- "):
            itens = []
            while i < len(linhas) and linhas[i].startswith("- "):
                itens.append(linhas[i][2:].strip())
                i += 1
            blocos.append(("ul", itens))
            continue
        if re.match(r"^\d+\.\s", linha):
            itens = []
            while i < len(linhas) and re.match(r"^\d+\.\s", linhas[i]):
                itens.append(re.sub(r"^\d+\.\s", "", linhas[i]).strip())
                i += 1
            blocos.append(("ol", itens))
            continue

        if not linha.strip():
            i += 1
            continue

        paragrafo = [linha.strip()]
        i += 1
        while i < len(linhas):
            prox = linhas[i].strip()
            if (
                not prox
                or prox.startswith(("#", "|", "```", "- "))
                or re.match(r"^\d+\.\s", prox)
                or re.fullmatch(r"-{3,}", prox)
            ):
                break
            paragrafo.append(prox)
            i += 1
        texto = " ".join(paragrafo)
        tipo = "caption" if texto.startswith(("**Figura", "**Tabela")) else "p"
        blocos.append((tipo, texto))
    return blocos


def limpar(texto: str) -> str:
    sem_negrito = texto.replace("**", "").replace("`", "")
    return re.sub(r"\*(.+?)\*", r"\1", sem_negrito)


def gerar_docx(blocos: list[tuple], destino: Path) -> None:
    doc = Document()
    estilo = doc.styles["Normal"]
    estilo.font.name = "Arial"
    estilo.font.size = Pt(10.5)

    for tipo, conteudo in blocos:
        if tipo == "title":
            p = doc.add_heading(limpar(conteudo), level=0)
            p.alignment = 1
        elif tipo == "h1":
            doc.add_heading(limpar(conteudo), level=1)
        elif tipo == "h2":
            doc.add_heading(limpar(conteudo), level=2)
        elif tipo == "caption":
            p = doc.add_paragraph()
            p.add_run(limpar(conteudo)).italic = True
        elif tipo in ("p", "ul", "ol"):
            itens = [conteudo] if tipo == "p" else conteudo
            for item in itens:
                p = doc.add_paragraph(style="List Bullet" if tipo == "ul" else
                                      "List Number" if tipo == "ol" else None)
                partes = item.split("**")
                for indice, parte in enumerate(partes):
                    if parte:
                        run = p.add_run(parte.replace("`", ""))
                        run.bold = indice % 2 == 1
                p.paragraph_format.space_after = Pt(6)
        elif tipo == "table":
            tabela = doc.add_table(rows=0, cols=len(conteudo[0]))
            tabela.style = "Table Grid"
            for linha in conteudo:
                celulas = tabela.add_row().cells
                for indice, valor in enumerate(linha):
                    celulas[indice].text = limpar(valor)
            doc.add_paragraph()
        elif tipo == "code":
            p = doc.add_paragraph()
            run = p.add_run(conteudo)
            run.font.name = "Courier New"
            run.font.size = Pt(8)
        elif tipo == "image":
            p = doc.add_paragraph()
            p.alignment = 1
            p.add_run().add_picture(conteudo, width=Cm(15))
    doc.save(destino)


def para_pdf(texto: str) -> str:
    seguro = (
        texto.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("`", "")
    )
    com_negrito = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", seguro)
    return re.sub(r"\*(.+?)\*", r"<i>\1</i>", com_negrito)


def gerar_pdf(blocos: list[tuple], destino: Path) -> None:
    fontes = Path("C:/Windows/Fonts")
    if (fontes / "arial.ttf").exists():
        pdfmetrics.registerFont(TTFont("ArialLocal", str(fontes / "arial.ttf")))
        pdfmetrics.registerFont(TTFont("ArialLocal-Bold", str(fontes / "arialbd.ttf")))
        pdfmetrics.registerFontFamily(
            "ArialLocal", normal="ArialLocal", bold="ArialLocal-Bold",
            italic="ArialLocal", boldItalic="ArialLocal-Bold",
        )
        nome_fonte = "ArialLocal"
    else:
        nome_fonte = "Helvetica"

    estilos = getSampleStyleSheet()
    titulo = ParagraphStyle("Titulo", parent=estilos["Title"], fontName=nome_fonte,
                            fontSize=17, leading=21, alignment=TA_CENTER, spaceAfter=14)
    h1 = ParagraphStyle("Secao", parent=estilos["Heading1"], fontName=nome_fonte,
                        fontSize=13, leading=16, spaceBefore=12, spaceAfter=6)
    h2 = ParagraphStyle("Subsecao", parent=estilos["Heading2"], fontName=nome_fonte,
                        fontSize=11, leading=14, spaceBefore=8, spaceAfter=4)
    corpo = ParagraphStyle("Corpo", parent=estilos["BodyText"], fontName=nome_fonte,
                           fontSize=9.5, leading=13, alignment=TA_JUSTIFY, spaceAfter=6)
    legenda = ParagraphStyle("Legenda", parent=corpo, fontName=nome_fonte, fontSize=8.5,
                             alignment=TA_CENTER, textColor=colors.HexColor("#444444"))
    celula = ParagraphStyle("Celula", parent=corpo, fontName=nome_fonte,
                            fontSize=7.5, leading=9.5, alignment=0, spaceAfter=0)
    codigo = ParagraphStyle("Codigo", parent=estilos["Code"], fontSize=7.5,
                            leading=9.5)

    historico: list = []
    for tipo, conteudo in blocos:
        if tipo == "title":
            historico.append(Paragraph(para_pdf(limpar(conteudo)), titulo))
        elif tipo == "h1":
            historico.append(Paragraph(para_pdf(limpar(conteudo)), h1))
        elif tipo == "h2":
            historico.append(Paragraph(para_pdf(limpar(conteudo)), h2))
        elif tipo == "caption":
            historico.append(Paragraph(para_pdf(limpar(conteudo)), legenda))
        elif tipo in ("p", "ul", "ol"):
            itens = [conteudo] if tipo == "p" else conteudo
            for item in itens:
                prefixo = "• " if tipo == "ul" else ""
                historico.append(Paragraph(prefixo + para_pdf(item), corpo))
        elif tipo == "table":
            dados = [[Paragraph(para_pdf(limpar(c)), celula) for c in linha]
                     for linha in conteudo]
            tabela = Table(dados, repeatRows=1, hAlign="LEFT")
            tabela.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            historico.append(KeepTogether([tabela, Spacer(1, 8)]))
        elif tipo == "code":
            historico.append(Preformatted(conteudo, codigo))
        elif tipo == "image":
            figura = Image(conteudo, width=15 * cm)
            altura_max = 11 * cm
            if figura.imageHeight > altura_max:
                fator = altura_max / figura.imageHeight
                figura.drawWidth = figura.imageWidth * fator
                figura.drawHeight = altura_max
            historico.append(figura)
            historico.append(Spacer(1, 6))

    documento = SimpleDocTemplate(
        str(destino), pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
        title="Artigo Científico - Tráfego Aéreo na RMBH",
        author="Flaviano Sousa Porto",
    )
    documento.build(historico)


def main() -> None:
    blocos = analisar(ORIGEM)
    com_imagens: list[tuple] = []
    for tipo, conteudo in blocos:
        com_imagens.append((tipo, conteudo))
        if tipo == "caption":
            correspondencia = re.search(r"Arquivo: `([^`]+)`", conteudo)
            if correspondencia:
                caminho = RAIZ / correspondencia.group(1)
                if caminho.exists():
                    com_imagens.append(("image", str(caminho)))
    blocos = com_imagens
    docx = RAIZ / "ARTIGO_CIENTIFICO.docx"
    pdf = RAIZ / "ARTIGO_CIENTIFICO.pdf"
    try:
        gerar_docx(blocos, docx)
    except PermissionError:
        docx = RAIZ / "ARTIGO_CIENTIFICO_REVISADO.docx"
        gerar_docx(blocos, docx)
    gerar_pdf(blocos, pdf)
    print(f"Blocos processados: {len(blocos)}")
    print(f"DOCX: {docx}")
    print(f"PDF:  {pdf}")


if __name__ == "__main__":
    main()
