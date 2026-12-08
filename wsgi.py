"""Ponto de entrada WSGI (PythonAnywhere ou qualquer servidor WSGI).

O PythonAnywhere não tem tela de variáveis de ambiente para web apps, então a
configuração vem do arquivo .env que fica nesta mesma pasta.
"""
import os
import sys

from dotenv import load_dotenv

PASTA_DO_PROJETO = os.path.dirname(os.path.abspath(__file__))
if PASTA_DO_PROJETO not in sys.path:
    sys.path.insert(0, PASTA_DO_PROJETO)

load_dotenv(os.path.join(PASTA_DO_PROJETO, ".env"))

from app import app as application  # noqa: E402
