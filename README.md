# Documentos

App pessoal (Streamlit) para guardar papéis em foto — recibo, receita, consulta,
exame, garantia — com **busca por palavra**, inclusive o texto lido da foto.

- **Senha obrigatória:** a senha vive em `st.secrets["senha"]`; sem ela o app não
  abre (fail-closed).
- **Foto enxuta:** a imagem é endireitada e encolhida (~300 KB) antes de guardar.
- **PDF pesquisável:** página 1 com a foto, página 2 com a ficha e o texto lido.
- **Google Drive:** a foto, o PDF e o índice (`_indice.json` / `_indice.csv`) são
  espelhados numa pasta `Documentos/`. Quem fala com o Drive é o **rclone**.
- **Leitor de texto:** Tesseract com o idioma português (`packages.txt`).

## Configuração (Streamlit Cloud → Secrets)

```toml
senha = "uma senha forte"

# o conteúdo de um rclone.conf com um remoto do tipo drive:
rclone_conf = '''
[floradrive]
type = drive
scope = drive
token = { … a chave do Google, gerada pelo rclone config … }
'''
```

## Rodar no PC

```
python -m venv .venv
./.venv/bin/pip install -r requirements.txt
./.venv/bin/python -m streamlit run app.py --server.port 8690
```

No PC a chave do Drive não vai nos Secrets: o rclone usa
`~/.config/rclone/rclone.conf`.

---

Este repositório contém **só o código** — nenhum documento, nenhuma foto,
nenhuma senha, nenhuma chave.
