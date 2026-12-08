"""Avisos para o administrador.

Hoje só registra no log que existe uma solicitação nova (o admin vê o aviso na tela
Usuários e o contador no menu). Para enviar e-mail no futuro, implemente o envio dentro
de `avisar_admin_solicitacao` (ex.: smtplib com credenciais vindas do .env).
NUNCA inclua senhas ou links de redefinição em log.
"""
import logging

log = logging.getLogger("ephen.auditoria")


def avisar_admin_solicitacao(usuario_id: int):
    """Chamado quando alguém pede para redefinir a senha em "Esqueci minha senha"."""
    log.info("acao=aviso_solicitacao_senha alvo=usuario:%s (envio de e-mail ainda não configurado)", usuario_id)
