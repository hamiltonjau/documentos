"""Configuração do app Documentos — constantes que não mudam sozinhas.

Nada aqui fala com a internet: é só o "mapa" do app.
"""

from __future__ import annotations

# Porta local (o cartão da Central e o serviço usam a mesma).
PORTA = 8690

NOME = "Documentos"
EMOJI = "🗂️"

# Os 6 tipos iniciais (o dono pode criar mais pela tela, a partir da Parte 2).
TIPOS = (
    "Recibo",
    "Receita",
    "Consulta",
    "Exame",
    "Garantia",
    "Outros",
)

# Pasta do Google Drive onde tudo fica (uma pasta só, decisão de 06/12/2026).
PASTA_DRIVE = "Documentos"

# O remoto do `rclone` já configurado neste PC (a chave do dono fica lá, não no
# código). Se um dia o remoto mudar de nome, muda só esta linha.
DRIVE_REMOTO = "floradrive"

# Tamanho máximo da maior aresta da foto guardada, e qualidade do JPEG.
# Calibrado para ~300 KB por documento: o Drive tem ~3,1 GB livres.
FOTO_MAX_LADO = 2000
FOTO_QUALIDADE = 82

# Limite de linhas no CSV do índice (proteção contra arquivo gigante).
MAX_FICHAS = 20000
