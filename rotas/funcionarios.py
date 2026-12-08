"""Cadastro de funcionários: lista, perfil (dados, horário e férias), PDFs, novo, editar, renovar e ativar/desativar.

O perfil só junta e mostra: os cálculos vêm de regras_horario.py (horas, almoço) e regras_ferias.py
(saldo). A edição de cada seção usa as rotas de sempre, que voltam para o perfil (web.depois_de_salvar).
"""
from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

import db
import pdf
import regras
import regras_ajuste as ra
import regras_ferias as rf
import regras_horario as rh
import seguranca
from web import (TAM_NOME, admin_obrigatorio, auditar, depois_de_salvar, enviar_pdf, funcionario_ou_404, ler_periodo,
                 login_obrigatorio, mostrar_erros, texto_do_form)

# Contrato renovado pode ir até, no máximo, 5 anos depois do fim atual (evita erro de digitação no ano).
ANOS_MAX_RENOVACAO = 5

bp = Blueprint("funcionarios", __name__, url_prefix="/funcionarios")

# Opções fixas do formulário de funcionário (a tela mostra só estas; o servidor recusa outras).
CARGOS = ["Estagiário", "PSS", "Contratado"]
SETORES = ["Administrativo", "Atendimento", "Financeiro"]
FILTROS = {"ativos": "Ativos", "inativos": "Inativos", "todos": "Todos"}


def ler_formulario():
    dados = {
        "nome": texto_do_form("nome", TAM_NOME),
        "cargo": request.form.get("cargo", "").strip(),
        "setor": request.form.get("setor", "").strip(),
        "inicio_contrato": request.form.get("inicio_contrato", "")[:10],
        "fim_contrato": request.form.get("fim_contrato", "")[:10],
    }
    erros = []
    if not dados["nome"]:
        erros.append("Informe o nome.")
    elif len(dados["nome"]) > TAM_NOME:
        erros.append(f"O nome pode ter até {TAM_NOME} caracteres.")
    if dados["cargo"] not in CARGOS:
        erros.append(f"Escolha o cargo: {', '.join(CARGOS)}.")
    if dados["setor"] not in SETORES:
        erros.append(f"Escolha o setor: {', '.join(SETORES)}.")
    erros += ler_periodo(dados["inicio_contrato"], dados["fim_contrato"], "do contrato")[2]
    return dados, erros


def historico_renovacoes(fid):
    return db.consultar("SELECT * FROM renovacoes WHERE funcionario_id = ? ORDER BY id DESC", (fid,))


def formulario(f, novo_cadastro, status=200):
    renovacoes = [] if novo_cadastro else historico_renovacoes(f["id"])
    return render_template("funcionario_form.html", f=f, novo=novo_cadastro, cargos=CARGOS, setores=SETORES,
                           renovacoes=renovacoes), status


def listar(filtro):
    sql = ("SELECT f.*, (SELECT COUNT(*) FROM renovacoes r WHERE r.funcionario_id = f.id) AS renovacoes "
           "FROM funcionarios f")
    if filtro in ("ativos", "inativos"):
        return db.consultar(sql + " WHERE f.ativo = ? ORDER BY f.nome", (filtro == "ativos",))
    return db.consultar(sql + " ORDER BY f.nome")


def ler_filtro():
    filtro = request.args.get("filtro", "ativos")
    return filtro if filtro in FILTROS else "ativos"


@bp.get("")
@login_obrigatorio
def lista():
    filtro = ler_filtro()
    return render_template("funcionarios.html", lista=listar(filtro), filtro=filtro, filtros=FILTROS)


@bp.get("/pdf")
@login_obrigatorio
def exportar_pdf():
    filtro = ler_filtro()
    conteudo = pdf.funcionarios(listar(filtro), FILTROS[filtro], g.usuario["nome"])
    return enviar_pdf(conteudo, f"funcionarios_{filtro}")


# ---------- Perfil ----------

ABREV_DIAS = ["seg", "ter", "qua", "qui", "sex"]
MAX_FERIAS_RESUMO = 4  # linhas de "Próximas e últimas férias"


def _dias_trabalhados(dias: list[int]) -> str:
    """[0, 1, 2, 3, 4] -> 'seg a sex'; [0, 2] -> 'seg, qua'."""
    if not dias:
        return "sem horário cadastrado"
    if len(dias) >= 3 and dias == list(range(dias[0], dias[-1] + 1)):
        return f"{ABREV_DIAS[dias[0]]} a {ABREV_DIAS[dias[-1]]}"
    return ", ".join(ABREV_DIAS[d] for d in dias)


def _ferias_resumo(periodos, hoje):
    """Até MAX_FERIAS_RESUMO períodos: as próximas (que ainda não acabaram) e as últimas, por data."""
    futuras = sorted((p for p in periodos if regras.para_data(p["fim"]) >= hoje), key=lambda p: str(p["inicio"]))
    passadas = sorted((p for p in periodos if regras.para_data(p["fim"]) < hoje), key=lambda p: str(p["inicio"]),
                      reverse=True)
    n_passadas = min(len(passadas), max(MAX_FERIAS_RESUMO // 2, MAX_FERIAS_RESUMO - len(futuras)))
    escolhidas = passadas[:n_passadas] + futuras[:MAX_FERIAS_RESUMO - n_passadas]
    return sorted(escolhidas, key=lambda p: str(p["inicio"]))


def dados_perfil(fid):
    regras.sincronizar_ferias()
    f = funcionario_ou_404(fid)
    atual = regras.contrato_atual(f)  # inativo também (sincronizar só olha os ativos)
    hoje = regras.hoje()
    vinc = rh.vinculo(f["cargo"])
    contratos = db.consultar("SELECT * FROM contratos WHERE funcionario_id = ? ORDER BY numero", (fid,))
    periodos = db.consultar(
        "SELECT fe.*, c.numero FROM ferias fe JOIN contratos c ON c.id = fe.contrato_id "
        "WHERE fe.funcionario_id = ? ORDER BY fe.inicio", (fid,))
    saldo = regras.saldos_de_ferias(fid, hoje)[fid]
    por_dia = {h["dia_semana"]: h for h in db.consultar("SELECT * FROM horarios WHERE funcionario_id = ?", (fid,))}

    semana = []
    for i, nome in enumerate(regras.DIAS_SEMANA):
        h = por_dia.get(i)
        trabalha = bool(h and h["entrada"] and h["saida"])
        semana.append({
            "dia": i, "nome": nome, "abrev": ABREV_DIAS[i], "h": h if trabalha else None,
            "minutos": rh.minutos_trabalhados(vinc, h["entrada"], h["saida"], h["almoco_inicio"], h["almoco_fim"])
            if trabalha else 0,
            "falta_almoco": trabalha and bool(rh.almoco_exigido(vinc, h["entrada"], h["saida"])) and not h["almoco_inicio"],
        })

    inicio, fim = regras.para_data(atual["inicio"]), regras.para_data(atual["fim"])
    total = (fim - inicio).days + 1
    contrato = {
        "nome": rf.nome_contrato(atual["numero"]), "inicio": inicio, "fim": fim, "faltam": (fim - hoje).days,
        "progresso": round(100 * min(max((hoje - inicio).days + 1, 0), total) / total),
    }
    contrato["vencendo"] = 0 <= contrato["faltam"] <= regras.DIAS_AVISO_CONTRATO
    contrato["vencido"] = contrato["faltam"] < 0

    # "A fazer": só o que exige ação. Cada item: texto, ação e (para admin) o link que resolve.
    voltar = {"voltar": "perfil"}
    afazer = []
    for p in periodos:
        if p["contrato_id"] != atual["id"]:
            continue
        if p["status"] == "Pendente":
            afazer.append({"texto": f"{p['periodo']}º período: {rf.dias_ferias(p['inicio'], p['fim'])} dias Pendentes, "
                                    "sem data marcada", "acao": "marcar a data",
                           "url": url_for("ferias.editar", feid=p["id"], **voltar)})
        elif p["status"] == "Prevista" and regras.para_data(p["fim"]) < hoje:
            afazer.append({"texto": f"{p['periodo']}º período Prevista terminou em {regras.formatar_data(p['fim'])}",
                           "acao": "marcar como Tirada", "url": url_for("ferias.editar", feid=p["id"], **voltar)})
    for d in semana:
        if d["falta_almoco"]:
            afazer.append({"texto": f"{d['nome']}: almoço não informado", "acao": "informar o almoço",
                           "url": url_for("horarios.editar", fid=fid, **voltar)})
    if f["ativo"] and (contrato["vencendo"] or contrato["vencido"]):
        quando = (f"venceu em {regras.formatar_data(fim)}" if contrato["vencido"] else
                  f"vence em {regras.formatar_data(fim)} ({contrato['faltam']} dias)")
        afazer.append({"texto": f"Contrato {quando}", "acao": "renovar",
                       "url": url_for("funcionarios.renovar", fid=fid, **voltar)})

    renovacoes = db.consultar("SELECT * FROM renovacoes WHERE funcionario_id = ? ORDER BY id", (fid,))
    for c in contratos:  # a renovação que encerrou cada contrato (quem, quando, o que houve com as férias)
        c["renovacao"] = next((r for r in renovacoes if str(r["inicio_anterior"])[:10] == str(c["inicio"])[:10]), None)
    from rotas import ajustes  # aqui dentro: evita import circular entre as rotas
    semana_atual = ajustes.semana_de(fid, hoje) if f["ativo"] else None
    ajustes_semana = [d for d in (semana_atual or {}).get("dias", []) if d["origem"] == "ajuste"]
    return {
        "ajustes_semana": ajustes_semana, "segunda_atual": ra.segunda_da_semana(hoje),
        "pode_ajustar": ra.pode_ajustar(vinc),
        "f": f, "vinculo": vinc, "hoje": hoje, "contrato": contrato, "contratos": contratos, "atual": atual,
        "renovacoes": renovacoes,
        "semana": semana, "carga": rh.carga_semanal(vinc, list(por_dia.values())),
        "dias_trabalhados": _dias_trabalhados([d["dia"] for d in semana if d["h"]]),
        "saldo": saldo, "periodos": periodos, "resumo_ferias": _ferias_resumo(periodos, hoje),
        "periodos_atuais": [p for p in periodos if p["contrato_id"] == atual["id"]],
        "afazer": afazer, "horarios": por_dia,
    }


@bp.get("/compativeis")
@login_obrigatorio
def compativeis():
    """Colegas do mesmo vínculo (estagiário/contratado) que podem assumir o turno inicio–fim na data sem choque (JSON)."""
    from rotas import ajustes  # aqui dentro: evita import circular entre as rotas
    try:
        fid = int(request.args.get("funcionario_id", ""))
        d = date.fromisoformat(request.args.get("data", ""))
        inicio, fim = request.args.get("inicio", ""), request.args.get("fim", "")
    except ValueError:
        abort(400)
    if not (rh.HORA_VALIDA.match(inicio) and rh.HORA_VALIDA.match(fim)) or fim <= inicio:
        abort(400)
    funcs = ajustes.carregar_funcionarios()
    turnos = ajustes.turnos_efetivos_no_dia(d)
    setor = funcs.get(fid, {}).get("setor")
    vinculo = funcs.get(fid, {}).get("vinculo")
    colegas = [{"id": i, "nome": f["nome"], "setor": f["setor"], "turnos": turnos.get(i, [])}
               for i, f in funcs.items() if i != fid and ra.troca_permitida(vinculo, f["vinculo"])]
    lista = ra.compativeis(colegas, d, inicio, fim)
    lista.sort(key=lambda c: (c["setor"] != setor, c["nome"]))  # mesmo setor primeiro
    return jsonify([{"id": c["id"], "nome": c["nome"], "setor": c["setor"], "turnos": c["turnos"]} for c in lista])


@bp.get("/<int:fid>")
@login_obrigatorio
def perfil(fid):
    d = dados_perfil(fid)
    return render_template("perfil.html", **d, rh=rh, nome_contrato=rf.nome_contrato, cargos=CARGOS, setores=SETORES,
                           dias_semana=regras.DIAS_SEMANA, status_ferias=regras.STATUS_FERIAS)


@bp.get("/<int:fid>/pdf")
@login_obrigatorio
def perfil_pdf(fid):
    d = dados_perfil(fid)
    return enviar_pdf(pdf.perfil(d, g.usuario["nome"]), f"funcionario_{fid}")


# ---------- Cadastro ----------

@bp.route("/novo", methods=["GET", "POST"])
@admin_obrigatorio
def novo():
    if request.method == "GET":
        return formulario({}, novo_cadastro=True)
    dados, erros = ler_formulario()
    if erros:
        mostrar_erros(erros)
        return formulario(dados, novo_cadastro=True, status=400)
    with db.transacao():
        fid = db.inserir(
            "INSERT INTO funcionarios (nome, cargo, setor, inicio_contrato, fim_contrato, ativo) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (dados["nome"], dados["cargo"], dados["setor"], dados["inicio_contrato"], dados["fim_contrato"], True))
        regras.sincronizar_ferias()
    auditar("funcionario_criado", alvo=f"funcionario:{fid}")
    flash(f"{dados['nome']} cadastrado(a).", "ok")
    return redirect(url_for("funcionarios.lista"))


@bp.route("/<int:fid>/editar", methods=["GET", "POST"])
@admin_obrigatorio
def editar(fid):
    f = funcionario_ou_404(fid)
    if request.method == "GET":
        return formulario(f, novo_cadastro=False)
    dados, erros = ler_formulario()
    if erros:
        mostrar_erros(erros)
        return formulario({**f, **dados}, novo_cadastro=False, status=400)
    with db.transacao():
        db.executar(
            "UPDATE funcionarios SET nome = ?, cargo = ?, setor = ?, inicio_contrato = ?, fim_contrato = ? WHERE id = ?",
            (dados["nome"], dados["cargo"], dados["setor"], dados["inicio_contrato"], dados["fim_contrato"], fid))
        regras.recalcular_periodos(fid, regras.tem_15_dias(fid))
        regras.sincronizar_ferias()
    auditar("funcionario_editado", alvo=f"funcionario:{fid}")
    flash("Dados atualizados.", "ok")
    return depois_de_salvar(fid, "contrato", url_for("funcionarios.lista"))


@bp.route("/<int:fid>/renovar", methods=["GET", "POST"])
@admin_obrigatorio
def renovar(fid):
    f = funcionario_ou_404(fid)
    if not f["ativo"]:
        flash("Reative o funcionário antes de renovar o contrato.", "erro")
        return redirect(url_for("funcionarios.lista", filtro="inativos"))
    novo_inicio = regras.para_data(f["fim_contrato"]) + timedelta(days=1)
    periodos = db.consultar("SELECT * FROM ferias WHERE contrato_id = ? ORDER BY periodo",
                            (regras.contrato_atual(f)["id"],))
    transfere = any(p["status"] != "Tirada" for p in periodos) or not periodos

    def tela(novo_fim, status=200):
        return render_template("renovar_form.html", f=f, novo_inicio=novo_inicio, novo_fim=novo_fim,
                               periodos=periodos, transfere=transfere, renovacoes=historico_renovacoes(fid)), status

    if request.method == "GET":
        return tela(regras.sugestao_de_renovacao(f).isoformat())
    texto = request.form.get("fim_contrato", "")[:10]
    _, novo_fim, erros = ler_periodo(novo_inicio.isoformat(), texto, "do novo contrato")
    if not erros and novo_fim > regras.somar_meses(novo_inicio, 12 * ANOS_MAX_RENOVACAO):
        erros.append(f"O novo contrato pode ter no máximo {ANOS_MAX_RENOVACAO} anos. Confira o ano.")
    if erros:
        mostrar_erros(erros)
        return tela(texto, status=400)
    with db.transacao():
        transferidas = regras.renovar_contrato(fid, novo_fim)
        db.inserir(
            "INSERT INTO renovacoes (funcionario_id, inicio_anterior, fim_anterior, inicio_novo, fim_novo, "
            "ferias_transferidas, autor, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (fid, str(f["inicio_contrato"])[:10], str(f["fim_contrato"])[:10], novo_inicio.isoformat(),
             novo_fim.isoformat(), transferidas, g.usuario["nome"], seguranca.para_texto(seguranca.agora_utc())))
    auditar("contrato_renovado", alvo=f"funcionario:{fid}",
            detalhe=f"até {regras.formatar_data(novo_fim)}" + ("; férias transferidas" if transferidas else ""))
    flash(f"Contrato de {f['nome']} renovado até {regras.formatar_data(novo_fim)}."
          + (" As férias não tiradas passaram para o novo contrato." if transferidas else ""), "ok")
    return depois_de_salvar(fid, "contrato", url_for("funcionarios.lista"))


@bp.post("/<int:fid>/ativo")
@admin_obrigatorio
def alternar(fid):
    f = db.consultar_um("SELECT nome, ativo FROM funcionarios WHERE id = ?", (fid,))
    if not f:
        abort(404)
    ativo = not bool(f["ativo"])
    with db.transacao():
        db.executar("UPDATE funcionarios SET ativo = ? WHERE id = ?", (ativo, fid))
        regras.sincronizar_ferias()
    auditar("funcionario_reativado" if ativo else "funcionario_desativado", alvo=f"funcionario:{fid}")
    flash(f"{f['nome']} {'reativado(a)' if ativo else 'desativado(a)'}.", "ok")
    return redirect(url_for("funcionarios.lista", filtro="todos" if ativo else "ativos"))


@bp.post("/<int:fid>/excluir")
@admin_obrigatorio
def excluir(fid):
    """Apaga o funcionário de vez, junto com as férias, os contratos e os horários dele."""
    f = db.consultar_um("SELECT nome FROM funcionarios WHERE id = ?", (fid,))
    if not f:
        abort(404)
    with db.transacao():
        db.executar("DELETE FROM ferias WHERE funcionario_id = ?", (fid,))
        db.executar("DELETE FROM horarios WHERE funcionario_id = ?", (fid,))
        db.executar("DELETE FROM horario_excecoes WHERE funcionario_id = ?", (fid,))
        db.executar("DELETE FROM renovacoes WHERE funcionario_id = ?", (fid,))
        db.executar("DELETE FROM contratos WHERE funcionario_id = ?", (fid,))
        db.executar("DELETE FROM funcionarios WHERE id = ?", (fid,))
    # O nome fica na auditoria para saber quem foi excluído (a tela não tem mais como mostrar).
    auditar("funcionario_excluido", alvo=f"funcionario:{fid}", detalhe=f["nome"])
    flash(f"{f['nome']} excluído(a).", "ok")
    return redirect(url_for("funcionarios.lista", filtro=ler_filtro()))
