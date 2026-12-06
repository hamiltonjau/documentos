"""Foto do documento: endireita, encolhe e vira JPEG leve.

Uma foto de celular tem 3–8 MB; guardada assim, o Drive de 3,1 GB livres enche
em pouco tempo. Aqui ela vira ~300 KB mantendo o texto legível (2000 px no maior
lado, qualidade 82).
"""

from __future__ import annotations

import io

from PIL import Image, ImageOps


class FotoRuim(ValueError):
    """A foto não pôde ser lida (arquivo corrompido, formato estranho…)."""


def otimizar(conteudo: bytes, max_lado: int = 2000, qualidade: int = 82) -> bytes:
    """Devolve os bytes de um JPEG otimizado (e endireitado pelo EXIF)."""
    if not conteudo:
        raise FotoRuim("o arquivo da foto chegou vazio.")
    try:
        imagem = Image.open(io.BytesIO(conteudo))
        imagem.load()
    except Exception as erro:                      # noqa: BLE001 — qualquer erro = foto ruim
        raise FotoRuim("não consegui abrir a foto (%s)." % erro) from erro

    imagem = ImageOps.exif_transpose(imagem)       # foto de celular deitada

    if imagem.mode in ("RGBA", "LA", "P"):
        # JPEG não tem transparência: põe fundo branco.
        fundo = Image.new("RGB", imagem.size, "white")
        em_rgba = imagem.convert("RGBA")
        fundo.paste(em_rgba, mask=em_rgba.split()[-1])
        imagem = fundo
    else:
        imagem = imagem.convert("RGB")

    imagem.thumbnail((max_lado, max_lado), Image.LANCZOS)

    saida = io.BytesIO()
    imagem.save(saida, "JPEG", quality=qualidade, optimize=True, progressive=True)
    return saida.getvalue()


def medidas(conteudo: bytes) -> tuple[int, int]:
    """(largura, altura) sem decodificar a imagem inteira."""
    try:
        with Image.open(io.BytesIO(conteudo)) as imagem:
            return imagem.size
    except Exception:                              # noqa: BLE001
        return (0, 0)
