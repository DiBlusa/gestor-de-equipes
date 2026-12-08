"""Férias: lista, PDF, mudar status, editar datas, restaurar datas e "deseja os 15 dias".

O saldo de cada funcionário aparece no perfil dele (rotas/funcionarios.py, /funcionarios/<id>#ferias).

As regras (6 meses, fim do contrato, divisão em 15 dias) ficam em regras.py; o saldo acumulado
entre contratos, em regras_ferias.py.
"""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import db
import pdf
import regras
import regras_ferias as rf
from web import (admin_obrigatorio, auditar, depois_de_salvar, enviar_pdf, ler_periodo, login_obrigatorio,
                 mostrar_erros)

bp = Blueprint("ferias", __name__, url_prefix="/ferias")

def saldos(fid=None) -> dict:
    """{funcionario_id: saldo} (regras.saldos_de_ferias)."""
    return regras.saldos_de_ferias(fid)


def avisar_se_passar_do_saldo(fid, status):
    """Aviso (não bloqueia) ao agendar férias com mais dias que o disponível."""
    if status not in rf.STATUS_AGENDADA:
        return
    s = saldos(fid).get(fid)
    if s and s["disponivel"] < 0:
        flash(f"Atenção: o agendado ({s['agendado']} dias) passa do saldo ({s['restantes']} dias) em "
              f"{-s['disponivel']} dias. As férias foram salvas mesmo assim.", "atencao")


def listar():
    regras.sincronizar_ferias()
    lista_ = db.consultar(
        "SELECT fe.*, fu.nome, fu.setor FROM ferias fe "
        "JOIN funcionarios fu ON fu.id = fe.funcionario_id "
        f"WHERE fu.ativo = ? AND {regras.SO_CONTRATO_ATUAL} ORDER BY fu.nome, fe.periodo", (True,))
    divididos = {r["funcionario_id"] for r in lista_ if r["periodo"] == 2}
    return lista_, divididos


@bp.get("")
@login_obrigatorio
def lista():
    periodos, divididos = listar()
    return render_template("ferias.html", lista=periodos, divididos=divididos, status=regras.STATUS_FERIAS,
                           saldos=saldos())


@bp.get("/pdf")
@login_obrigatorio
def exportar_pdf():
    periodos, divididos = listar()
    return enviar_pdf(pdf.ferias(periodos, divididos, saldos(), g.usuario["nome"]), "ferias")


# A página separada de saldo virou a seção Férias do perfil: as URLs antigas redirecionam.
@bp.get("/funcionario/<int:fid>")
@login_obrigatorio
def funcionario(fid):
    return redirect(url_for("funcionarios.perfil", fid=fid, _anchor="ferias"), 301)


@bp.get("/funcionario/<int:fid>/pdf")
@login_obrigatorio
def funcionario_pdf(fid):
    return redirect(url_for("funcionarios.perfil_pdf", fid=fid), 301)


def _ferias_ou_404(feid):
    fe = db.consultar_um("SELECT funcionario_id FROM ferias WHERE id = ?", (feid,))
    if not fe:
        abort(404)
    return fe


@bp.post("/<int:feid>/status")
@admin_obrigatorio
def mudar_status(feid):
    status = request.form.get("status")
    if status not in regras.STATUS_FERIAS:
        abort(400)
    fe = _ferias_ou_404(feid)
    with db.transacao():
        db.executar("UPDATE ferias SET status = ? WHERE id = ?", (status, feid))
        # Se voltou para um status automático, a regra dos 6 meses decide entre Aguardando/Pendente.
        regras.sincronizar_ferias()
    auditar("ferias_status", alvo=f"funcionario:{fe['funcionario_id']}", detalhe=f"status {status}")
    avisar_se_passar_do_saldo(fe["funcionario_id"], status)
    return depois_de_salvar(fe["funcionario_id"], "ferias", url_for("ferias.lista"))


@bp.route("/<int:feid>/editar", methods=["GET", "POST"])
@admin_obrigatorio
def editar(feid):
    fe = db.consultar_um(
        "SELECT fe.*, fu.nome, fu.inicio_contrato, fu.fim_contrato FROM ferias fe "
        "JOIN funcionarios fu ON fu.id = fe.funcionario_id WHERE fe.id = ?", (feid,))
    if not fe:
        abort(404)
    saldo = saldos(fe["funcionario_id"]).get(fe["funcionario_id"])

    def tela(dados_fe, codigo=200):
        return render_template("ferias_form.html", fe=dados_fe, status=regras.STATUS_FERIAS, saldo=saldo,
                               agendadas=sorted(rf.STATUS_AGENDADA)), codigo

    if request.method == "GET":
        return tela(fe)
    dados = {"inicio": request.form.get("inicio", "")[:10], "fim": request.form.get("fim", "")[:10],
             "status": request.form.get("status", "")}
    ini, fim, erros = ler_periodo(dados["inicio"], dados["fim"], "das férias")
    if dados["status"] not in regras.STATUS_FERIAS:
        erros.append("Status inválido.")
    if erros:
        mostrar_erros(erros)
        return tela({**fe, **dados}, 400)
    with db.transacao():
        db.executar("UPDATE ferias SET inicio = ?, fim = ?, status = ?, datas_manuais = ? WHERE id = ?",
                    (ini.isoformat(), fim.isoformat(), dados["status"], True, feid))
        # Mantém a regra dos 6 meses para os status automáticos (Aguardando/Pendente).
        regras.sincronizar_ferias()
    auditar("ferias_editada", alvo=f"funcionario:{fe['funcionario_id']}", detalhe=f"{fe['periodo']}º período")
    flash(f"Férias de {fe['nome']} ({fe['periodo']}º período) atualizadas.", "ok")
    avisar_se_passar_do_saldo(fe["funcionario_id"], dados["status"])
    return depois_de_salvar(fe["funcionario_id"], "ferias", url_for("ferias.lista"))


@bp.post("/<int:feid>/restaurar")
@admin_obrigatorio
def restaurar(feid):
    fe = _ferias_ou_404(feid)
    fid = fe["funcionario_id"]
    with db.transacao():
        db.executar("UPDATE ferias SET datas_manuais = ? WHERE id = ?", (False, feid))
        regras.recalcular_periodos(fid, regras.tem_15_dias(fid))
    auditar("ferias_restaurada", alvo=f"funcionario:{fid}")
    flash("Datas restauradas para o padrão.", "ok")
    return depois_de_salvar(fid, "ferias", url_for("ferias.lista"))


@bp.post("/funcionario/<int:fid>/quinze")
@admin_obrigatorio
def quinze_dias(fid):
    if not db.consultar_um("SELECT id FROM funcionarios WHERE id = ?", (fid,)):
        abort(404)
    dividir = request.form.get("dividir")
    if dividir not in ("0", "1"):
        abort(400)
    with db.transacao():
        regras.recalcular_periodos(fid, dividir == "1")
    auditar("ferias_quinze", alvo=f"funcionario:{fid}", detalhe="dividiu" if dividir == "1" else "juntou")
    return depois_de_salvar(fid, "ferias", url_for("ferias.lista"))
