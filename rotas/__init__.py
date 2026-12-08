"""As telas do app, separadas por assunto (cada arquivo é um Blueprint do Flask).

    acesso        login, logout, esqueci minha senha, Google, minha senha
    consulta      painel inicial e o PDF dele
    funcionarios  cadastro de funcionários
    ferias        férias
    horarios      horários de trabalho
    ajustes       ajuste de horário (exceções por data, com aprovação)
    usuarios      contas de acesso, backup e comandos de terminal (só admin)
    auditoria     registro de quem fez o quê (só admin)
"""
from rotas import acesso, ajustes, auditoria, consulta, ferias, funcionarios, horarios, usuarios

BLUEPRINTS = [acesso.bp, consulta.bp, funcionarios.bp, ferias.bp, horarios.bp, ajustes.bp, usuarios.bp, auditoria.bp]
