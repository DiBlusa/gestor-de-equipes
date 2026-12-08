"""Mecanismos de segurança: sessões no servidor, limite de tentativas, auditoria,
cabeçalhos HTTP e checagem da SECRET_KEY.

Usa só a biblioteca padrão (secrets, hashlib, logging) e o banco do app.
Horários gravados em UTC (texto ISO); exibidos no horário de Brasília.
"""
import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler

import db
from regras import FUSO

UTC = timezone.utc
_FORMATO = "%Y-%m-%d %H:%M:%S"

# ---------- Tempo ----------

def agora_utc() -> datetime:
    return datetime.now(UTC)


def para_texto(momento: datetime) -> str:
    return momento.astimezone(UTC).strftime(_FORMATO)


def de_texto(texto: str) -> datetime:
    return datetime.strptime(str(texto)[:19], _FORMATO).replace(tzinfo=UTC)


def para_brasilia(texto) -> str:
    """'2026-11-29 18:05:00' (UTC) -> '29/11/2026 15:05' (Brasília)."""
    if not texto:
        return ""
    return de_texto(texto).astimezone(FUSO).strftime("%d/%m/%Y %H:%M")


# ---------- Sessões no servidor ----------

INATIVIDADE_MAXIMA = timedelta(minutes=30)
DURACAO_MAXIMA = timedelta(hours=8)
_ATUALIZAR_A_CADA = timedelta(seconds=60)  # não grava "último acesso" a cada clique


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def criar_sessao(usuario_id=None, principal=False) -> str:
    """Cria a sessão e devolve o token (que vai, assinado, no cookie)."""
    token = secrets.token_urlsafe(32)
    agora = para_texto(agora_utc())
    db.inserir("INSERT INTO sessoes (token_hash, usuario_id, principal, criada_em, ultimo_acesso) "
               "VALUES (?, ?, ?, ?, ?)", (_hash_token(token), usuario_id, bool(principal), agora, agora))
    return token


def validar_sessao(token: str | None):
    """Devolve (sessao, motivo). motivo = None (ok), 'inexistente' ou 'expirada'."""
    if not token:
        return None, "inexistente"
    s = db.consultar_um("SELECT * FROM sessoes WHERE token_hash = ?", (_hash_token(token),))
    if not s:
        return None, "inexistente"
    agora = agora_utc()
    if agora - de_texto(s["ultimo_acesso"]) > INATIVIDADE_MAXIMA or agora - de_texto(s["criada_em"]) > DURACAO_MAXIMA:
        db.executar("DELETE FROM sessoes WHERE id = ?", (s["id"],))
        return None, "expirada"
    if agora - de_texto(s["ultimo_acesso"]) > _ATUALIZAR_A_CADA:
        db.executar("UPDATE sessoes SET ultimo_acesso = ? WHERE id = ?", (para_texto(agora), s["id"]))
    return s, None


def encerrar_sessao(token: str | None):
    if token:
        db.executar("DELETE FROM sessoes WHERE token_hash = ?", (_hash_token(token),))


def encerrar_sessoes_do_usuario(usuario_id=None, principal=False, exceto_token: str | None = None):
    """Derruba todas as sessões da conta (ex.: troca de senha, bloqueio, exclusão)."""
    exceto = _hash_token(exceto_token) if exceto_token else ""
    if principal:
        db.executar("DELETE FROM sessoes WHERE principal = ? AND token_hash <> ?", (True, exceto))
    else:
        db.executar("DELETE FROM sessoes WHERE usuario_id = ? AND token_hash <> ?", (usuario_id, exceto))


def limpar_sessoes_vencidas():
    limite_uso = para_texto(agora_utc() - INATIVIDADE_MAXIMA)
    limite_total = para_texto(agora_utc() - DURACAO_MAXIMA)
    db.executar("DELETE FROM sessoes WHERE ultimo_acesso < ? OR criada_em < ?", (limite_uso, limite_total))


# ---------- Limite de tentativas ----------

JANELA = timedelta(minutes=15)
LIMITE_POR_CONTA = 5      # erros seguidos -> conta bloqueada por 15 min
LIMITE_POR_IP = 20        # tentativas por IP a cada 15 min
TAMANHO_CHAVE = 254


def _chave(conta: str | None) -> str | None:
    return conta.strip().lower()[:TAMANHO_CHAVE] if conta else None


def registrar_tentativa(tipo: str, conta: str | None, ip: str | None, sucesso: bool):
    conta = _chave(conta)
    with db.transacao():
        if sucesso and conta:  # acertou: zera o contador daquela conta
            db.executar("DELETE FROM tentativas WHERE tipo = ? AND conta = ? AND sucesso = ?", (tipo, conta, False))
        db.inserir("INSERT INTO tentativas (tipo, conta, ip, sucesso, criado_em) VALUES (?, ?, ?, ?, ?)",
                   (tipo, conta, ip, bool(sucesso), para_texto(agora_utc())))


def bloqueio_da_conta(tipo: str, conta: str | None):
    """Até quando a conta está bloqueada (datetime UTC) ou None."""
    conta = _chave(conta)
    if not conta:
        return None
    desde = para_texto(agora_utc() - JANELA)
    erros = db.consultar(
        "SELECT criado_em FROM tentativas WHERE tipo = ? AND conta = ? AND sucesso = ? AND criado_em >= ? "
        "ORDER BY criado_em DESC", (tipo, conta, False, desde))
    if len(erros) < LIMITE_POR_CONTA:
        return None
    ate = de_texto(erros[0]["criado_em"]) + JANELA
    return ate if ate > agora_utc() else None


def ip_bloqueado(tipo: str, ip: str | None, limite: int = LIMITE_POR_IP) -> bool:
    if not ip:
        return False
    desde = para_texto(agora_utc() - JANELA)
    n = db.consultar_um("SELECT COUNT(*) AS n FROM tentativas WHERE tipo = ? AND ip = ? AND criado_em >= ?",
                        (tipo, ip, desde))["n"]
    return n >= limite


def desbloquear_conta(conta: str):
    db.executar("DELETE FROM tentativas WHERE conta = ? AND sucesso = ?", (_chave(conta), False))


def limpar_tentativas_antigas():
    db.executar("DELETE FROM tentativas WHERE criado_em < ?", (para_texto(agora_utc() - timedelta(days=1)),))


# ---------- Auditoria e log ----------

log = logging.getLogger("ephen.auditoria")


def configurar_log(pasta: str):
    """Arquivo de log com rotação (5 arquivos de até 1 MB), horário de Brasília."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        os.makedirs(pasta, exist_ok=True)
        handler = RotatingFileHandler(os.path.join(pasta, "app.log"), maxBytes=1_000_000,
                                      backupCount=5, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()  # sem permissão de escrita: vai para o log do servidor
    formato = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    formato.converter = lambda t: datetime.fromtimestamp(t, FUSO).timetuple()
    handler.setFormatter(formato)
    log.addHandler(handler)


def auditar(acao: str, *, autor: dict | None, ip: str | None, alvo: str | None = None, detalhe: str | None = None):
    """Registra um evento. NUNCA passe senha, token, cookie ou dado pessoal desnecessário."""
    nome_autor = None
    autor_id = None
    if autor:
        autor_id = autor.get("id")
        nome_autor = "admin principal" if autor.get("principal") else f"usuario:{autor_id}"
    db.inserir("INSERT INTO auditoria (criado_em, autor_id, autor, acao, alvo, detalhe, ip) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (para_texto(agora_utc()), autor_id, nome_autor, acao, alvo, (detalhe or "")[:300] or None, ip))
    log.info("acao=%s autor=%s alvo=%s ip=%s %s", acao, nome_autor or "-", alvo or "-", ip or "-", detalhe or "")


# ---------- Cabeçalhos HTTP ----------

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
    "object-src 'none'",
])


def aplicar_cabecalhos(resposta, https: bool):
    h = resposta.headers
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if https:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    # Páginas e PDFs com dados pessoais não ficam no cache do navegador nem de proxies.
    if not resposta.mimetype.startswith(("text/css", "application/javascript", "text/javascript",
                                         "image/", "font/")):
        h["Cache-Control"] = "no-store"
        h["Pragma"] = "no-cache"
    return resposta


# ---------- SECRET_KEY ----------

_CHAVES_DE_EXEMPLO = {
    "cole-aqui-a-chave-gerada", "cole aqui a chave gerada pelo gerar_hash.py", "changeme", "secret",
    "dev", "development", "chave", "minha-chave", "your-secret-key", "sua-chave-secreta",
}


def problema_na_secret_key(chave: str) -> str | None:
    """Motivo pelo qual a chave é inaceitável, ou None se estiver boa."""
    if not chave:
        return "está vazia"
    if chave.strip().lower() in _CHAVES_DE_EXEMPLO or "cole" in chave.lower():
        return "é o valor de exemplo do .env.exemplo"
    if len(chave) < 32:
        return "é curta demais (mínimo 32 caracteres)"
    if len(set(chave)) < 10:
        return "é previsível demais (poucos caracteres diferentes)"
    return None
