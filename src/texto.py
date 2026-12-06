"""Ler o texto da foto (OCR) e montar o PDF pesquisável.

Duas peças, ambas sem internet:

1. **OCR** com o Tesseract (programa do sistema, instalado com `sudo apt install
   tesseract-ocr tesseract-ocr-por`). Se ele não estiver instalado, o app avisa —
   nunca finge que leu.
2. **PDF** com `reportlab`: página 1 a foto, página 2 a ficha + o texto lido.
   O texto é texto de verdade dentro do PDF, então o Google Drive e qualquer
   leitor de PDF acham por palavra (`Ctrl+F`).
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer)

IDIOMA = "por"
MARGEM = 18 * mm


class LeitorIndisponivel(RuntimeError):
    """O Tesseract não está instalado nesta máquina (ou não está no PATH)."""


# ------------------------------------------------------------------ OCR


def tesseract_instalado() -> bool:
    return shutil.which("tesseract") is not None


def idiomas_do_tesseract() -> list[str]:
    """Os idiomas que o Tesseract consegue ler (ex.: ['eng', 'por', 'osd'])."""
    if not tesseract_instalado():
        return []
    try:
        saida = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                               text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    linhas = (saida.stdout or "").splitlines()
    return [l.strip() for l in linhas if l.strip() and " " not in l.strip()]


def ler_texto(jpeg: bytes, idioma: str = IDIOMA, timeout: int = 90) -> str:
    """Devolve o texto que aparece na foto (string vazia se não achar nada)."""
    if not jpeg:
        return ""
    if not tesseract_instalado():
        raise LeitorIndisponivel(
            "O leitor de texto (Tesseract) não está instalado. No PC, o Hamilton "
            "roda: sudo apt install tesseract-ocr tesseract-ocr-por")

    with tempfile.TemporaryDirectory(prefix="documentos-ocr-") as pasta:
        arquivo = Path(pasta) / "foto.jpg"
        arquivo.write_bytes(jpeg)
        try:
            resultado = subprocess.run(
                ["tesseract", str(arquivo), "-", "-l", idioma, "--psm", "3"],
                capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired as erro:
            raise RuntimeError("o leitor de texto demorou demais nesta foto.") from erro
        except OSError as erro:
            raise LeitorIndisponivel("não consegui executar o Tesseract: %s" % erro) from erro

    if resultado.returncode != 0:
        erro = (resultado.stderr or b"").decode("utf-8", "replace").strip()
        raise RuntimeError("o leitor de texto falhou: %s" % (erro or "erro desconhecido"))

    return limpar_texto(resultado.stdout.decode("utf-8", "replace"))


def limpar_texto(texto: str) -> str:
    """Tira lixo do OCR sem inventar conteúdo."""
    if not texto:
        return ""
    texto = texto.replace("\x0c", "\n")            # quebra de página do Tesseract
    linhas = [re.sub(r"[ \t]+", " ", l).strip() for l in texto.splitlines()]
    # Junta linhas em branco seguidas (o OCR gosta de deixar 5 seguidas).
    juntas: list[str] = []
    for linha in linhas:
        if not linha and (not juntas or not juntas[-1]):
            continue
        juntas.append(linha)
    return "\n".join(juntas).strip()


# ------------------------------------------------------------------ PDF


def _seguro(texto: str) -> str:
    """Escapa para o Paragraph e troca o que a fonte padrão não desenha."""
    texto = str(texto or "").replace("\t", "    ")
    return escape(texto.encode("cp1252", "replace").decode("cp1252"))


def _estilos():
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle("titulo", parent=base["Title"], fontSize=16,
                                 leading=20, spaceAfter=6),
        "secao": ParagraphStyle("secao", parent=base["Heading2"], fontSize=12,
                                leading=15, spaceBefore=10, spaceAfter=4),
        "campo": ParagraphStyle("campo", parent=base["BodyText"], fontSize=10.5,
                                leading=14, spaceAfter=2),
        "texto": ParagraphStyle("texto", parent=base["BodyText"], fontSize=9.5,
                                leading=12.5, spaceAfter=1),
    }


def _bloco_ficha(ficha: dict) -> list:
    """A ficha impressa: os mesmos campos que estão no app."""
    from . import regra

    est = _estilos()
    partes = [
        Paragraph(_seguro("Ficha do documento"), est["titulo"]),
        Paragraph("<b>Nome:</b> %s" % _seguro(ficha.get("nome")), est["campo"]),
        Paragraph("<b>Tipo:</b> %s" % _seguro(ficha.get("tipo")), est["campo"]),
        Paragraph("<b>Data:</b> %s" % _seguro(regra.data_legivel(ficha.get("data"))),
                  est["campo"]),
        Paragraph("<b>Valor:</b> %s" % _seguro(regra.formatar_reais(ficha.get("valor"))),
                  est["campo"]),
        Paragraph("<b>Arquivo:</b> %s" % _seguro(ficha.get("nome_arquivo")), est["campo"]),
    ]
    if ficha.get("descritivo"):
        partes.append(Paragraph("<b>Descritivo:</b> %s" % _seguro(ficha["descritivo"]),
                                est["campo"]))

    texto = (ficha.get("texto") or "").strip()
    partes.append(Paragraph(_seguro("Texto lido da foto"), est["secao"]))
    if texto:
        for linha in texto.splitlines():
            partes.append(Paragraph(_seguro(linha) or "&nbsp;", est["texto"]))
    else:
        partes.append(Paragraph(
            "<i>O leitor de texto não encontrou texto nesta foto (ou ainda não "
            "foi executado).</i>", est["texto"]))
    return partes


def gerar_pdf(jpeg: bytes, ficha: dict, destino: Path | str) -> Path:
    """Foto na página 1; ficha + texto lido na página 2 (ou mais, se for longo)."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(destino), pagesize=A4, leftMargin=MARGEM, rightMargin=MARGEM,
        topMargin=MARGEM, bottomMargin=MARGEM,
        title=str(ficha.get("nome_arquivo") or ficha.get("nome") or "Documento"),
        author="Documentos — Apps Hamilton",
        subject="%s · %s" % (ficha.get("tipo") or "", ficha.get("nome") or ""),
    )

    largura_pagina, altura_pagina = A4
    disponivel = (largura_pagina - 2 * MARGEM, altura_pagina - 2 * MARGEM)

    leitor = ImageReader(io.BytesIO(jpeg))
    largura, altura = leitor.getSize()
    escala = min(disponivel[0] / largura, disponivel[1] / altura)
    imagem = Image(io.BytesIO(jpeg), width=largura * escala, height=altura * escala)

    partes = [imagem, PageBreak(), *_bloco_ficha(ficha)]
    doc.build(partes)
    return destino
