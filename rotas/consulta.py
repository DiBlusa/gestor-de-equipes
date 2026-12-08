"""Consulta: o painel inicial (indicadores, contratos vencendo e calendário de férias) e o PDF dele."""
from collections import Counter

from flask import Blueprint, g, redirect, render_template, url_for

import db
import pdf
import regras
from regras import para_data
from web import enviar_pdf, login_obrigatorio

bp = Blueprint("consulta", __name__)


def dados_consulta():
    regras.sincronizar_ferias()
    hoje = regras.hoje()
    todos = db.consultar("SELECT * FROM funcionarios")
    ativos = [f for f in todos if f["ativo"]]
    vencendo = sorted(
        (f for f in ativos if 0 <= (para_data(f["fim_contrato"]) - hoje).days <= regras.DIAS_AVISO_CONTRATO),
        key=lambda f: para_data(f["fim_contrato"]))

    por_setor = Counter((f["setor"] or "Sem setor") for f in ativos).most_common()
    por_cargo = Counter((f["cargo"] or "Sem cargo") for f in ativos).most_common()

    lista_ferias = db.consultar(
        "SELECT fe.*, fu.nome FROM ferias fe JOIN funcionarios fu ON fu.id = fe.funcionario_id "
        f"WHERE fu.ativo = ? AND {regras.SO_CONTRATO_ATUAL} ORDER BY fe.inicio", (True,))
    status_ferias = Counter(r["status"] for r in lista_ferias)

    # Calendário: próximos 12 meses, começando no mês atual.
    meses = []
    for i in range(12):
        ref = regras.somar_meses(hoje.replace(day=1), i)
        itens = [r for r in lista_ferias
                 if (para_data(r["inicio"]).year, para_data(r["inicio"]).month) == (ref.year, ref.month)]
        meses.append({"nome": f"{regras.MESES[ref.month - 1]} {ref.year}", "itens": itens})

    return dict(
        total=len(todos), ativos=len(ativos), inativos=len(todos) - len(ativos),
        vencendo=vencendo, por_setor=por_setor, por_cargo=por_cargo,
        status_ferias=status_ferias, status_lista=regras.STATUS_FERIAS, meses=meses, hoje=hoje,
        lista_ferias=lista_ferias, dias_aviso=regras.DIAS_AVISO_CONTRATO)


@bp.get("/")
@login_obrigatorio
def inicio():
    return redirect(url_for("consulta.painel"))


@bp.get("/consulta")
@login_obrigatorio
def painel():
    return render_template("consulta.html", **dados_consulta())


@bp.get("/consulta/pdf")
@login_obrigatorio
def exportar_pdf():
    return enviar_pdf(pdf.consulta(dados_consulta(), g.usuario["nome"]), "consulta")
