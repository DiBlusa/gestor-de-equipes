"""Tela de auditoria (só admin): quem fez o quê, quando e de onde."""
from datetime import date, datetime, time, timedelta

from flask import Blueprint, render_template, request

import db
import seguranca
from regras import FUSO
from web import admin_obrigatorio, nomes_dos_funcionarios

bp = Blueprint("auditoria", __name__, url_prefix="/auditoria")

NOMES_ACOES = {
    "login_ok": "Entrou", "login_falha": "Senha errada", "login_bloqueado": "Tentativa durante bloqueio",
    "conta_bloqueada_por_tentativas": "Conta bloqueada (tentativas)", "login_recusado_conta_bloqueada": "Login de conta bloqueada",
    "logout": "Saiu", "senha_trocada": "Trocou a própria senha", "senha_atual_incorreta": "Errou a senha atual",
    "senha_redefinida": "Redefiniu a senha", "senha_solicitada": "Pediu redefinição de senha",
    "usuario_criado": "Criou usuário", "usuario_liberado": "Liberou usuário", "usuario_bloqueado": "Bloqueou usuário",
    "usuario_promovido": "Promoveu a admin", "usuario_rebaixado": "Rebaixou a visualizador",
    "usuario_desbloqueado": "Desbloqueou tentativas", "usuario_excluido": "Excluiu usuário",
    "funcionario_criado": "Cadastrou funcionário", "funcionario_editado": "Editou funcionário",
    "funcionario_desativado": "Desativou funcionário", "funcionario_reativado": "Reativou funcionário",
    "funcionario_excluido": "Excluiu funcionário", "contrato_renovado": "Renovou contrato",
    "ferias_status": "Mudou status de férias", "ferias_editada": "Editou datas de férias",
    "ferias_restaurada": "Restaurou datas de férias", "ferias_quinze": "Mudou \"15 dias\"",
    "ajuste_criado": "Pediu ajuste de horário", "ajuste_aprovado": "Aprovou ajuste de horário",
    "ajuste_recusado": "Recusou ajuste de horário", "ajuste_cancelado": "Cancelou ajuste de horário",
    "horario_alterado": "Alterou horário", "escala_almoco": "Salvou escala de almoço", "backup_baixado": "Baixou backup",
    "google_vinculado": "Vinculou conta Google", "login_google_recusado": "Google recusado (não cadastrado)",
    "admin_cli": "Admin criado/redefinido pelo terminal",
}


def nome_do_alvo(alvo, nomes_usuarios, nomes_funcionarios):
    if not alvo:
        return ""
    tipo, _, ident = alvo.partition(":")
    if tipo == "usuario" and ident.isdigit():
        return nomes_usuarios.get(int(ident), f"usuário #{ident} (excluído)")
    if tipo == "funcionario" and ident.isdigit():
        return nomes_funcionarios.get(int(ident), f"funcionário #{ident} (excluído)")
    return alvo


def ler_data_filtro(campo):
    try:
        return date.fromisoformat(request.args.get(campo, ""))
    except ValueError:
        return None


@bp.get("")
@admin_obrigatorio
def lista():
    de, ate = ler_data_filtro("de"), ler_data_filtro("ate")
    quem = request.args.get("usuario", "")
    sql, params = "SELECT * FROM auditoria WHERE 1 = 1", []
    if de:  # datas escolhidas no horário de Brasília -> intervalo em UTC
        sql += " AND criado_em >= ?"
        params.append(seguranca.para_texto(datetime.combine(de, time.min, tzinfo=FUSO)))
    if ate:
        sql += " AND criado_em < ?"
        params.append(seguranca.para_texto(datetime.combine(ate + timedelta(days=1), time.min, tzinfo=FUSO)))
    if quem == "principal":
        sql += " AND autor = ?"
        params.append("admin principal")
    elif quem.isdigit():
        sql += " AND (autor_id = ? OR alvo = ?)"
        params += [int(quem), f"usuario:{quem}"]
    eventos = db.consultar(sql + " ORDER BY criado_em DESC, id DESC LIMIT 500", tuple(params))
    usuarios = db.consultar("SELECT id, nome FROM usuarios ORDER BY nome")
    nomes_u = {u["id"]: u["nome"] for u in usuarios}
    nomes_f = nomes_dos_funcionarios()
    for e in eventos:
        e["acao_nome"] = NOMES_ACOES.get(e["acao"], e["acao"])
        e["autor_nome"] = ("admin principal" if e["autor"] == "admin principal"
                           else nomes_u.get(e["autor_id"], f"usuário #{e['autor_id']}") if e["autor_id"] else "—")
        e["alvo_nome"] = nome_do_alvo(e["alvo"], nomes_u, nomes_f)
        tipo, _, ident = (e["alvo"] or "").partition(":")
        # Funcionário que ainda existe: a tela mostra o nome como link para o perfil.
        e["alvo_funcionario"] = int(ident) if tipo == "funcionario" and ident.isdigit() and int(ident) in nomes_f else None
    return render_template("auditoria.html", eventos=eventos, usuarios=usuarios,
                           filtro={"de": de, "ate": ate, "usuario": quem})
