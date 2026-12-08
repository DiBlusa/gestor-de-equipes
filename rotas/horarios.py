"""Horários de trabalho (segunda a sexta): grade, carga horária, almoço, escala de almoço e PDF.

As regras (almoço por vínculo, carga horária, cobertura por setor e sugestão de escala)
ficam em regras_horario.py, em funções puras. Aqui só lemos o banco e montamos as telas.
"""
from datetime import date

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

import db
import pdf
import regras
import regras_horario as rh
from web import admin_obrigatorio, auditar, depois_de_salvar, enviar_pdf, login_obrigatorio, mostrar_erros

bp = Blueprint("horarios", __name__, url_prefix="/horarios")

CAMPOS = ("entrada", "saida", "almoco_inicio", "almoco_fim")


def grade_horarios():
    funcs = db.consultar("SELECT id, nome, cargo, setor FROM funcionarios WHERE ativo = ? ORDER BY nome", (True,))
    grade = {}
    for h in db.consultar("SELECT * FROM horarios"):
        grade.setdefault(h["funcionario_id"], {})[h["dia_semana"]] = h
    return funcs, grade


def pessoas_do_dia(funcs, grade, dia: int):
    """Quem trabalha no dia, no formato que o regras_horario espera."""
    pessoas = []
    for f in funcs:
        h = grade.get(f["id"], {}).get(dia)
        if h and h["entrada"] and h["saida"]:
            pessoas.append({**f, **{c: h.get(c) or "" for c in CAMPOS}})
    return pessoas


def cargas(funcs, grade):
    return {f["id"]: rh.carga_semanal(rh.vinculo(f["cargo"]), list(grade.get(f["id"], {}).values())) for f in funcs}


def alertas_da_semana(funcs, grade):
    """[(dia, mensagem)] dos setores abaixo do mínimo em algum dia."""
    return [(i, msg) for i, nome in enumerate(regras.DIAS_SEMANA)
            for msg in rh.alertas_de_cobertura(pessoas_do_dia(funcs, grade, i), nome)]


def sem_almoco(funcs, grade):
    """{fid: [dias]} de quem precisa de almoço e ainda não tem (horários salvos antes do almoço existir)."""
    faltando = {}
    for f in funcs:
        vinc = rh.vinculo(f["cargo"])
        for i, h in grade.get(f["id"], {}).items():
            if rh.almoco_exigido(vinc, h["entrada"], h["saida"]) and not h.get("almoco_inicio"):
                faltando.setdefault(f["id"], []).append(i)
    return faltando


def montar_escala(pessoas):
    """Grupos por setor (na ordem de MIN_ATENDENDO_POR_SETOR) + quem está sem setor válido."""
    cob = rh.cobertura(pessoas)
    grupos = [{"setor": s, "pessoas": [p for p in pessoas if p.get("setor") == s], **cob[s]}
              for s in rh.MIN_ATENDENDO_POR_SETOR]
    sem_setor = [p for p in pessoas if not rh.setor_valido(p)]
    return grupos, sem_setor


def ler_dia(dia: int):
    if not 0 <= dia < len(regras.DIAS_SEMANA):
        abort(404)
    return regras.DIAS_SEMANA[dia]


# ---------- Telas ----------

@bp.get("")
@login_obrigatorio
def lista():
    funcs, grade = grade_horarios()
    return render_template("horarios.html", funcs=funcs, grade=grade, dias_semana=regras.DIAS_SEMANA,
                           cargas=cargas(funcs, grade), alertas=alertas_da_semana(funcs, grade),
                           sem_almoco=sem_almoco(funcs, grade), duracao=rh.formatar_duracao)


@bp.get("/pdf")
@login_obrigatorio
def exportar_pdf():
    funcs, grade = grade_horarios()
    escalas = []
    for i, nome in enumerate(regras.DIAS_SEMANA):
        pessoas = pessoas_do_dia(funcs, grade, i)
        grupos, sem_setor = montar_escala(pessoas)
        escalas.append({"dia": nome, "grupos": grupos, "sem_setor": sem_setor})
    conteudo = pdf.horarios(funcs, grade, cargas(funcs, grade), escalas, g.usuario["nome"])
    return enviar_pdf(conteudo, "horarios")


@bp.route("/<int:fid>", methods=["GET", "POST"])
@admin_obrigatorio
def editar(fid):
    f = db.consultar_um("SELECT id, nome, cargo, setor FROM funcionarios WHERE id = ?", (fid,))
    if not f:
        abort(404)
    vinc = rh.vinculo(f["cargo"])

    def tela(atuais, erros_por_dia=None, status=200):
        return render_template("horario_form.html", f=f, atuais=atuais, dias_semana=regras.DIAS_SEMANA, vinculo=vinc,
                               rh=rh, carga=rh.carga_semanal(vinc, list(atuais.values())),
                               erros_por_dia=erros_por_dia or {}), status

    if request.method == "GET":
        return tela({h["dia_semana"]: h for h in db.consultar("SELECT * FROM horarios WHERE funcionario_id = ?", (fid,))})

    atuais, erros_por_dia = {}, {}
    for i in range(len(regras.DIAS_SEMANA)):
        valores = {c: request.form.get(f"{c}_{i}", "").strip()[:5] for c in CAMPOS}
        if not any(valores.values()):
            continue
        atuais[i] = valores
        erros = rh.validar_dia(vinc, *(valores[c] for c in CAMPOS))
        if erros:  # a tela mostra cada erro logo abaixo da linha do dia
            erros_por_dia[i] = [e[:1].upper() + e[1:] for e in erros]
    if erros_por_dia:
        dias = ", ".join(regras.DIAS_SEMANA[i] for i in erros_por_dia)
        mostrar_erros([f"Nada foi salvo. Confira o horário de: {dias}."])
        return tela(atuais, erros_por_dia, status=400)
    with db.transacao():  # apaga e grava os 5 dias juntos: ou tudo, ou nada
        db.executar("DELETE FROM horarios WHERE funcionario_id = ?", (fid,))
        for i, v in atuais.items():
            db.inserir("INSERT INTO horarios (funcionario_id, dia_semana, entrada, saida, almoco_inicio, almoco_fim) "
                       "VALUES (?, ?, ?, ?, ?, ?)",
                       (fid, i, v["entrada"], v["saida"], v["almoco_inicio"] or None, v["almoco_fim"] or None))
    auditar("horario_alterado", alvo=f"funcionario:{fid}")
    flash(f"Horário de {f['nome']} salvo.", "ok")
    return depois_de_salvar(fid, "horario", url_for("horarios.lista"))  # a lista mostra os alertas de cobertura


@bp.get("/<int:fid>/semana")
@login_obrigatorio
def semana(fid):
    """Semana efetiva oficial (JSON): cada dia com turnos e origem ("base" ou "ajuste"), total, carga e saldo."""
    from rotas import ajustes  # aqui dentro: rotas/ajustes.py usa as mesmas tabelas, sem import circular
    try:
        ref = date.fromisoformat(request.args.get("data", ""))
    except ValueError:
        ref = regras.hoje()
    resultado = ajustes.semana_de(fid, ref)
    if resultado is None:
        abort(404)
    return jsonify(resultado)


def tela_escala(dia, pessoas, *, rascunho=False, avisos=(), status=200):
    grupos, sem_setor = montar_escala(pessoas)
    return render_template("escala.html", dia=dia, nome_dia=regras.DIAS_SEMANA[dia], dias_semana=regras.DIAS_SEMANA,
                           grupos=grupos, sem_setor=sem_setor, faixas=[rh.hhmm(t) for t in rh.faixas()],
                           rh=rh, rascunho=rascunho, avisos=avisos,
                           alertas=rh.alertas_de_cobertura(pessoas, regras.DIAS_SEMANA[dia])), status


@bp.get("/escala/<int:dia>")
@login_obrigatorio
def escala(dia):
    ler_dia(dia)
    funcs, grade = grade_horarios()
    return tela_escala(dia, pessoas_do_dia(funcs, grade, dia))


@bp.get("/escala/<int:dia>/sugerir")
@admin_obrigatorio
def sugerir(dia):
    """Mostra a sugestão como rascunho: nada é gravado até o admin clicar em Salvar."""
    nome = ler_dia(dia)
    funcs, grade = grade_horarios()
    pessoas = pessoas_do_dia(funcs, grade, dia)
    sugestao, avisos = rh.sugerir_almocos(pessoas, nome)
    for p in pessoas:
        p["almoco_inicio"], p["almoco_fim"] = sugestao.get(p["id"], ("", ""))
    return tela_escala(dia, pessoas, rascunho=True, avisos=avisos)


@bp.post("/escala/<int:dia>")
@admin_obrigatorio
def salvar_escala(dia):
    nome = ler_dia(dia)
    funcs, grade = grade_horarios()
    pessoas = pessoas_do_dia(funcs, grade, dia)
    erros = []
    for p in pessoas:
        p["almoco_inicio"] = request.form.get(f"almoco_inicio_{p['id']}", "").strip()[:5]
        p["almoco_fim"] = request.form.get(f"almoco_fim_{p['id']}", "").strip()[:5]
        erros += [f"{p['nome']}: {e}" for e in rh.validar_dia(rh.vinculo(p["cargo"]), p["entrada"], p["saida"],
                                                            p["almoco_inicio"], p["almoco_fim"])]
    if request.form.get("acao") == "conferir":  # só recalcula a grade, sem gravar
        mostrar_erros(erros)
        return tela_escala(dia, pessoas, rascunho=True)
    if erros:
        mostrar_erros(erros)
        return tela_escala(dia, pessoas, rascunho=True, status=400)
    with db.transacao():
        for p in pessoas:
            db.executar("UPDATE horarios SET almoco_inicio = ?, almoco_fim = ? WHERE funcionario_id = ? AND dia_semana = ?",
                        (p["almoco_inicio"] or None, p["almoco_fim"] or None, p["id"], dia))
    auditar("escala_almoco", detalhe=nome)
    flash(f"Escala de almoço de {nome.lower()} salva.", "ok")
    return redirect(url_for("horarios.escala", dia=dia))
