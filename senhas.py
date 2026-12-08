"""Senhas: hash (argon2id), política e senha temporária.

- Hash novo: argon2id (biblioteca argon2-cffi, parâmetros recomendados pela própria
  biblioteca / RFC 9106). Nada de criptografia caseira.
- Hashes antigos do werkzeug ("scrypt:..." / "pbkdf2:...") continuam funcionando:
  no próximo login certo o hash é refeito em argon2id (migração transparente).
- Senha nunca é guardada, mostrada ou registrada em texto puro (nem em log).
"""
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from werkzeug.security import check_password_hash

_ph = PasswordHasher()  # argon2id, t=3, m=64 MiB, p=4 (padrão da biblioteca)

SENHA_MINIMA = 8
SENHA_MAXIMA = 128  # evita gastar CPU/memória à toa com "senhas" gigantes

# Senhas mais comuns (lista pequena embutida; comparação sem maiúsculas/minúsculas).
SENHAS_COMUNS = frozenset("""
123456 1234567 12345678 123456789 1234567890 12345678910 0123456789 11111111 00000000
12341234 88888888 87654321 99999999 123123123 11223344 147258369 qwerty qwerty123 qwertyui
qwertyuiop asdfghjk asdfghjkl zxcvbnm password password1 password123 passw0rd senha senha123
senha1234 senha12345 mudar123 mudar@123 trocar123 abc12345 abcd1234 abcdefgh iloveyou
admin admin123 admin1234 administrador root1234 welcome welcome1 bemvindo bemvindo1 brasil
brasil123 brasil2024 brasil2025 brasil2026 flamengo flamengo1 corinthians palmeiras vasco123
fluminense botafogo sãopaulo saopaulo gremio123 cruzeiro internacional ephen
ephen123 ephen2026 organizacao empresa123 funcionario estagiario estagiario123
funcionario funcionario123 servidor servidor123 dragon123 monkey123 sunshine princess
football baseball master123 superman batman123 letmein1 trustno1 jesus123 deusefiel
deus1234 amor1234 teamo123 familia1 familia123 minhasenha 1q2w3e4r 1qaz2wsx q1w2e3r4
""".split())


def gerar_hash(senha: str) -> str:
    return _ph.hash(senha)


def conferir(hash_salvo: str | None, senha: str) -> tuple[bool, bool]:
    """Confere a senha. Devolve (confere, precisa_refazer_hash)."""
    if not hash_salvo:
        return False, False
    if hash_salvo.startswith("$argon2"):
        try:
            _ph.verify(hash_salvo, senha)
        except (VerificationError, InvalidHashError):
            return False, False
        return True, _ph.check_needs_rehash(hash_salvo)
    # Formato antigo (werkzeug). Se conferir, o chamador refaz o hash em argon2id.
    try:
        return check_password_hash(hash_salvo, senha), True
    except (ValueError, TypeError):
        return False, False


# Hash qualquer: usado para gastar o MESMO tempo quando a conta não existe
# (assim o tempo de resposta não revela se o e-mail está cadastrado).
_HASH_FALSO = gerar_hash(secrets.token_urlsafe(16))


def gastar_tempo_igual(senha: str):
    conferir(_HASH_FALSO, senha)


def problemas_na_senha(senha: str, *, atual: str | None = None) -> list[str]:
    """Lista os problemas da senha nova (lista vazia = senha aceita)."""
    erros = []
    if len(senha) < SENHA_MINIMA:
        erros.append(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
    elif len(senha) > SENHA_MAXIMA:
        erros.append(f"A senha pode ter no máximo {SENHA_MAXIMA} caracteres.")
    elif senha.strip().lower() in SENHAS_COMUNS or len(set(senha)) <= 2:
        erros.append("Essa senha é muito comum ou fácil de adivinhar. Escolha outra.")
    if atual is not None and senha == atual:
        erros.append("A nova senha precisa ser diferente da atual.")
    return erros


# Sem caracteres que se confundem ao ditar/copiar (0/O, 1/l/I).
_ALFABETO_TEMPORARIA = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def gerar_temporaria(tamanho: int = 14) -> str:
    """Senha temporária forte e aleatória (módulo secrets), mostrada uma única vez ao admin."""
    return "".join(secrets.choice(_ALFABETO_TEMPORARIA) for _ in range(tamanho))
