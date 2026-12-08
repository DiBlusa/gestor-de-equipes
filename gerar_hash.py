"""Gera o hash (argon2id) da senha do admin principal e uma SECRET_KEY aleatória.

Uso:  python gerar_hash.py
Copie as duas linhas impressas para o arquivo .env.
"""
import getpass
import secrets

import senhas

senha = getpass.getpass("Senha do admin principal: ")
problemas = senhas.problemas_na_senha(senha)
if problemas:
    raise SystemExit(" ".join(problemas))
if senha != getpass.getpass("Repita a senha: "):
    raise SystemExit("As senhas não conferem.")

print("\nCopie estas linhas para o .env:\n")
print(f"SECRET_KEY={secrets.token_hex(32)}")
print(f"ADMIN_PASSWORD_HASH='{senhas.gerar_hash(senha)}'")
print("\n(No env.yaml do Cloud Run, use os mesmos valores entre aspas duplas.)")
