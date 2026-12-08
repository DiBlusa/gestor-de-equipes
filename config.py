"""Configuração do app, lida do arquivo .env (ou das variáveis de ambiente).

Este módulo é importado ANTES de todos os outros do app: ele carrega o .env, que define
DATABASE_URL e SQLITE_PATH (lidos pelo db.py). Variáveis já definidas no ambiente
(ex.: Cloud Run) têm prioridade sobre o .env.

Use sempre `config.NOME` (e não `from config import NOME`), para os testes poderem trocar
um valor em tempo de execução.
"""
import os
import secrets
import sys

from dotenv import load_dotenv

PASTA_DO_PROJETO = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(PASTA_DO_PROJETO, ".env"))

import seguranca  # noqa: E402  (depois do .env: importa o db)


def env_texto(nome: str, padrao: str = "") -> str:
    return os.environ.get(nome, padrao).strip()


def env_bool(nome: str, padrao: bool = False) -> bool:
    valor = env_texto(nome).lower()
    return padrao if not valor else valor in ("1", "true", "sim", "yes", "on")


# Modo debug = SOMENTE rodando "python app.py" no PC. Pelo WSGI (PythonAnywhere), pelo
# Gunicorn, pelo comando "flask" ou nos testes, nunca é debug.
_principal = getattr(sys.modules.get("__main__"), "__file__", None) or ""
MODO_DEBUG = os.path.abspath(_principal) == os.path.join(PASTA_DO_PROJETO, "app.py")

SECRET_KEY = env_texto("SECRET_KEY")
_problema = seguranca.problema_na_secret_key(SECRET_KEY)
if _problema:
    if not MODO_DEBUG:
        raise RuntimeError(
            f"SECRET_KEY inválida: {_problema}. Gere uma com 'python gerar_hash.py' e coloque no "
            "arquivo .env (veja o .env.exemplo). O app não sobe sem uma chave forte.")
    SECRET_KEY = secrets.token_hex(32)  # só para testar no PC

# Cookie só por HTTPS: ligado por padrão fora do PC (dá para desligar só de propósito no .env).
COOKIE_SEGURO = env_bool("SESSION_COOKIE_SECURE", padrao=not MODO_DEBUG)
# PythonAnywhere/Cloud Run ficam atrás de um proxy HTTPS.
ATRAS_DE_PROXY = not MODO_DEBUG and env_bool("ATRAS_DE_PROXY", padrao=True)

ADMIN_USER = env_texto("ADMIN_USER", "admin")

# Nome do sistema e da organização que o usa (cabeçalho, login, rodapé e PDFs).
NOME_SISTEMA = "Ephen — Gerenciador de Funcionários"
NOME_ORGANIZACAO = env_texto("NOME_ORGANIZACAO", "Organização Exemplo") or "Organização Exemplo"
ADMIN_PASSWORD_HASH = env_texto("ADMIN_PASSWORD_HASH")
# Senha em texto puro: aceita só no "python app.py", para testar no PC.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "") if MODO_DEBUG else ""

GOOGLE_CLIENT_ID = env_texto("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = env_texto("GOOGLE_CLIENT_SECRET")

LOG_DIR = env_texto("LOG_DIR") or os.path.join(PASTA_DO_PROJETO, "logs")
