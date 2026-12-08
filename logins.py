"""Login dos usuários: primeira letra do primeiro nome + último sobrenome.

Exemplos:
    "Carlos Eduardo Conceição"   -> "cconceicao"
    "Ana Maria da Silva Filho" -> "asilva"   (Filho, Júnior, Neto... são ignorados)
    "Carlos"                   -> "carlos"

Se o login já existir, ganha um número no final: "cconceicao2", "cconceicao3"...
"""
import os
import re
import unicodedata

TAM_LOGIN = 40
LOGIN_VALIDO = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")

# Partes que não contam como "último sobrenome".
_SUFIXOS = {"filho", "filha", "junior", "jr", "neto", "neta", "sobrinho", "sobrinha",
            "segundo", "terceiro"}


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def para_busca(texto: str) -> str:
    """Texto para comparar em buscas: sem acento e sem diferença de maiúsculas ("João" -> "joao")."""
    return _sem_acento(texto or "").casefold().strip()


def base_do_login(nome: str) -> str:
    """Login "ideal" para o nome, sem conferir se já existe."""
    partes = [re.sub(r"[^a-z0-9]", "", p) for p in _sem_acento(nome).lower().split()]
    partes = [p for p in partes if p]
    if not partes:
        return "usuario"
    while len(partes) > 2 and partes[-1] in _SUFIXOS:
        partes.pop()
    base = partes[0] if len(partes) == 1 else partes[0][0] + partes[-1]
    if len(base) < 2:
        base += "1"
    return base[:TAM_LOGIN]


def reservados() -> set[str]:
    """Logins que nenhuma conta do banco pode ter (o admin principal do .env)."""
    return {os.environ.get("ADMIN_USER", "admin").strip().lower()}


def login_livre(nome: str, ja_usados: set[str]) -> str:
    """Primeiro login disponível para o nome: base, base2, base3..."""
    base = base_do_login(nome)
    ocupados = ja_usados | reservados()
    if base not in ocupados:
        return base
    n = 2
    while True:
        sufixo = str(n)
        candidato = base[:TAM_LOGIN - len(sufixo)] + sufixo
        if candidato not in ocupados:
            return candidato
        n += 1
