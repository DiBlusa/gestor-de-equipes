"""Ajuste de horário: tela "Ajustar horário", simulação em tempo real, troca com colega, pedidos e decisão.

As contas e validações ficam em regras_ajuste.py (funções puras); aqui só lemos/gravamos o banco.

Permissões:
- admin e visualizador podem SIMULAR e CRIAR ajustes (para estagiários e contratados) e CANCELAR os que criaram
  enquanto estiverem pendentes. É a única escrita permitida ao visualizador (app.py, POST_DE_QUALQUER_LOGADO).
- só o admin APROVA ou RECUSA (com motivo opcional). Só exceções de ajustes APROVADOS valem no horário oficial.
"""
from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

import db
import logins
import regras
import regras_ajuste as ra
import regras_horario as rh
import seguranca
from rotas.horarios import grade_horarios
from web import admin_obrigatorio, auditar, chave_usuario, limpar_texto, login_obrigatorio, nomes_dos_funcionarios

bp = Blueprint("ajustes", __name__, url_prefix="/ajustes")
TAM_MOTIVO_RECUSA = 300


# ---------- Leitura do banco ----------

def carregar_funcionarios(ids=None) -> dict:
    """{fid: {"nome", "setor", "cargo", "vinculo", "base"}} dos funcionários ativos (ou só dos ids pedidos).
    "base" é a escala base ({dia_semana: linha de horarios}), lida por rotas/horarios.grade_horarios."""
    funcs, grade = grade_horarios()
    if ids is not None:
        funcs = [f for f in funcs if f["id"] in set(ids)]
    return {f["id"]: {"nome": f["nome"], "setor": f["setor"], "cargo": f["cargo"], "vinculo": rh.vinculo(f["cargo"]),
                      "base": grade.get(f["id"], {})} for f in funcs}


def _excecao(linha) -> dict:
    return {"ajuste_id": linha["ajuste_id"], "funcionario_id": linha["funcionario_id"],
            "data": regras.para_data(linha["data"]), "inicio": linha["inicio"], "fim": linha["fim"],
            "almoco_inicio": linha.get("almoco_inicio"), "almoco_fim": linha.get("almoco_fim")}


def excecoes_aprovadas(ids, sem_ajuste=None):
    """Exceções de ajustes APROVADOS dos funcionários, e a ordem de cada ajuste (aprovado mais recente vence)."""
    if not ids:
        return [], {}
    marcas = ",".join("?" * len(ids))
    linhas = db.consultar(
        "SELECT e.*, a.decidido_em FROM horario_excecoes e JOIN ajustes_horario a ON a.id = e.ajuste_id "
        f"WHERE a.status = ? AND e.funcionario_id IN ({marcas})", ("APROVADO", *ids))
    linhas = [l for l in linhas if l["ajuste_id"] != sem_ajuste]
    ordem = {l["ajuste_id"]: (str(l["decidido_em"] or ""), l["ajuste_id"]) for l in linhas}
    return [_excecao(l) for l in linhas], ordem


def prioridade_com(ordem: dict, ajuste_em_analise):
    """O ajuste em análise vence; entre os aprovados, o decidido por último."""
    return lambda aid: (1, "", 0) if aid == ajuste_em_analise else (0, *ordem.get(aid, ("", 0)))


class Contexto:
    """Funcionários ativos e exceções aprovadas, lidos uma vez (a troca testa muitas combinações)."""

    def __init__(self, ajuste_id=0):
        self.ajuste_id = ajuste_id
        self.funcs = carregar_funcionarios()
        self.excecoes, ordem = excecoes_aprovadas(list(self.funcs), sem_ajuste=ajuste_id)
        self.prioridade = prioridade_com(ordem, ajuste_id)
        self._oficial = {}

    def turnos(self, fid, d: date) -> list[dict]:
        """Turnos oficiais (base ou ajuste aprovado) de um funcionário numa data."""
        if fid not in self._oficial:
            self._oficial[fid] = ra.excecoes_vigentes([e for e in self.excecoes if e["funcionario_id"] == fid],
                                                      self.prioridade)
        f = self.funcs.get(fid)
        return ra.turnos_no_dia(f["vinculo"], f["base"], self._oficial[fid], d) if f else []

    def erros_vinculo(self, tipo, dias) -> list[str]:
        """Regra 5: só estagiário e contratado; troca só entre o mesmo vínculo."""
        envolvidos = sorted({x["funcionario_id"] for x in dias})
        return ra.validar_vinculos(ra.tipo_atual(tipo), [
            (self.funcs[i]["nome"], self.funcs[i]["vinculo"]) for i in envolvidos if i in self.funcs])

    def analisar(self, dias, semana_foco=None, mostrar=()) -> dict:
        ids = {x["funcionario_id"] for x in dias} | set(mostrar)
        funcs = {i: f for i, f in self.funcs.items() if i in ids}
        return ra.analisar(funcs, self.excecoes, self.ajuste_id, [x for x in dias if x["funcionario_id"] in funcs],
                           self.prioridade, semana_foco)


def semana_de(fid: int, d: date) -> dict | None:
    """Semana efetiva oficial (só ajustes aprovados) de um funcionário ativo."""
    r = Contexto().analisar([], ra.segunda_da_semana(d), mostrar=[fid])
    return r["funcionarios"][0]["semanas"][0] if r["funcionarios"] else None


def turnos_efetivos_no_dia(d: date) -> dict:
    """{fid: [turnos]} de todos os ativos numa data (base ou ajuste aprovado)."""
    ctx = Contexto()
    return {fid: ctx.turnos(fid, d) for fid in ctx.funcs}


def dias_do_ajuste(ajuste_id) -> list[dict]:
    """As exceções gravadas de um ajuste, no formato do pedido ([{funcionario_id, data, turnos}])."""
    dias = {}
    for e in db.consultar("SELECT * FROM horario_excecoes WHERE ajuste_id = ? ORDER BY data, inicio", (ajuste_id,)):
        d = regras.para_data(e["data"])
        dia = dias.setdefault((e["funcionario_id"], d), {"funcionario_id": e["funcionario_id"], "data": d, "turnos": []})
        if e["inicio"] and e["fim"]:
            dia["turnos"].append(ra.turno(e["inicio"], e["fim"], e.get("almoco_inicio"), e.get("almoco_fim")))
    return list(dias.values())


def _resumo_gravado(p, nomes) -> str:
    """O resumo salvo no pedido; pedidos antigos (sem resumo) mostram os dias."""
    if p.get("resumo"):
        return p["resumo"]
    partes = [f"{nomes.get(x['funcionario_id'], 'funcionário excluído')}: {ra.rotulo_dia(x['data'])} "
              f"{ra.turnos_txt(x['turnos'])}" for x in dias_do_ajuste(p["id"])]
    return "; ".join(partes) + "." if partes else ""


def preparar_pedido(p, nomes):
    p["resumo_txt"] = _resumo_gravado(p, nomes)
    p["status_nome"] = ra.STATUS.get(p["status"], p["status"])
    p["tipo_nome"] = ra.nome_tipo(p["tipo"])
    return p


TAM_BUSCA = 80


def listar_pedidos(busca="", limite=100):
    """Pedidos do mais novo para o mais antigo. Com busca: só os pedidos em que algum funcionário do ajuste
    (na troca, o funcionário ou o colega) tem o nome que contém o texto, sem diferença de acento/maiúscula.

    A comparação sem acento é feita em Python (logins.para_busca); a consulta usa só os ids encontrados,
    sempre como parâmetros."""
    nomes = nomes_dos_funcionarios()
    termo = logins.para_busca(busca)
    if not termo:
        pedidos = db.consultar("SELECT * FROM ajustes_horario ORDER BY id DESC LIMIT ?", (limite,))
        return [preparar_pedido(p, nomes) for p in pedidos]
    ids = [i for i, nome in nomes.items() if termo in logins.para_busca(nome)]
    if not ids:
        return []
    marcas = ",".join("?" * len(ids))
    pedidos = db.consultar(
        "SELECT * FROM ajustes_horario a WHERE EXISTS (SELECT 1 FROM horario_excecoes e WHERE e.ajuste_id = a.id "
        f"AND e.funcionario_id IN ({marcas})) ORDER BY a.id DESC LIMIT ?", (*ids, limite))
    return [preparar_pedido(p, nomes) for p in pedidos]


# ---------- Leitura do pedido (JSON da tela) ----------

def _hora(valor) -> str | None:
    valor = str(valor or "").strip()
    return valor or None


def ler_turnos(brutos):
    """[{inicio, fim, almoco_inicio?, almoco_fim?}] -> turnos validados no formato HH:MM (ou ValueError)."""
    turnos = []
    for t in brutos or []:
        tt = ra.turno(_hora(t.get("inicio")), _hora(t.get("fim")), _hora(t.get("almoco_inicio")), _hora(t.get("almoco_fim")))
        if not (tt["inicio"] and tt["fim"]):
            raise ValueError("informe a entrada e a saída.")
        if any(v and not rh.HORA_VALIDA.match(v) for v in tt.values()):
            raise ValueError("informe os horários no formato HH:MM.")
        turnos.append(tt)
    return turnos


def ler_pedido(dados) -> tuple[str, str, list, list]:
    """Valida o formato do JSON de um pedido "Trocar horário". Devolve (tipo, motivo, dias, erros)."""
    erros = []
    tipo = str(dados.get("tipo") or "")
    motivo = limpar_texto(dados.get("motivo"), ra.TAM_MOTIVO)
    if len(motivo) > ra.TAM_MOTIVO:
        erros.append(f"O motivo pode ter até {ra.TAM_MOTIVO} caracteres.")
    brutos = dados.get("dias")
    if not isinstance(brutos, list):
        return tipo, motivo, [], ["Pedido inválido."]
    dias = []
    for bruto in brutos[:ra.MAX_DIAS_POR_AJUSTE + 1]:
        try:
            fid = int(bruto["funcionario_id"])
            d = date.fromisoformat(str(bruto["data"]))
        except (KeyError, TypeError, ValueError):
            return tipo, motivo, [], ["Pedido inválido."]
        try:
            dias.append({"funcionario_id": fid, "data": d, "turnos": ler_turnos(bruto.get("turnos"))})
        except (ValueError, AttributeError) as e:
            erros.append(f"{ra.rotulo_dia(d)}: {e}")
    ativos = [f["id"] for f in db.consultar("SELECT id FROM funcionarios WHERE ativo = ?", (True,))]
    erros += ra.validar_pedido(tipo, dias, ativos)
    return tipo, motivo, dias, erros


def _semana_foco(dados):
    try:
        return ra.segunda_da_semana(date.fromisoformat(str(dados.get("semana"))))
    except ValueError:
        return None


def _slot(bruto, d=None):
    """{"data"?, "inicio", "fim"} -> {"data": date, "inicio", "fim"} (ValueError se inválido)."""
    if not isinstance(bruto, dict):
        raise ValueError
    inicio, fim = str(bruto.get("inicio", "")), str(bruto.get("fim", ""))
    if not (rh.HORA_VALIDA.match(inicio) and rh.HORA_VALIDA.match(fim)):
        raise ValueError
    return {"data": d or date.fromisoformat(str(bruto.get("data"))), "inicio": inicio, "fim": fim}


# ---------- Trocar com colega ----------

def opcoes_troca(ctx: Contexto, fid: int, de: dict, para: dict | None) -> list[dict]:
    """Colegas com quem a troca é possível, testando cada combinação com as regras de regras_ajuste:
    caso A (com "para"): o "para" é um horário do colega, de mesma duração, e a troca fecha no próprio dia;
    caso B (sem "para"): o colega cobre o "de" e há pelo menos uma compensação em outro dia que fecha os dois."""
    segunda = ra.segunda_da_semana(de["data"])
    a = ctx.funcs.get(fid)
    if not a or not ra.pode_ajustar(a["vinculo"]):
        return []
    colegas = []
    for b, func_b in ctx.funcs.items():
        if b == fid or not ra.troca_permitida(a["vinculo"], func_b["vinculo"]):
            continue  # só estagiário com estagiário e contratado com contratado
        turnos_b = ctx.turnos(b, de["data"])
        if para and not any(t["inicio"] == para["inicio"] and t["fim"] == para["fim"] for t in turnos_b):
            continue  # o "para" precisa ser um horário do colega neste dia
        livres = [t for t in turnos_b if not (para and t["inicio"] == para["inicio"] and t["fim"] == para["fim"])]
        if any(ra.sobrepoe(de, t) for t in livres):
            continue  # o colega já trabalha no horário que vai cobrir
        opcao = {"id": b, "nome": func_b["nome"], "setor": func_b["setor"], "turnos": turnos_b,
                 "fecha_no_dia": False, "compensacoes": []}
        if para:
            # Caso A (mesmo dia): só vale se fecha ali mesmo (mesma duração, sem choque, 4h/8h, saldo 0).
            # Não existe compensação em outro dia para a troca no mesmo dia.
            dias, turnos, erro = ra.montar_troca(ctx.turnos, fid, b, de, para, None)
            if not erro and ctx.analisar(dias, segunda)["ok"]:
                opcao.update(fecha_no_dia=True, dias=_json_dias(dias),
                             resumo=ra.resumo_troca(a["nome"], func_b["nome"], de["data"], turnos["de"],
                                                    turnos["para"], None, None))
        else:
            # Caso B (dois dias): o colega cobre o "De"; o funcionário assume um horário do colega em outro dia.
            for i in range(ra.DIAS_UTEIS):
                d = segunda + timedelta(days=i)
                if d == de["data"]:
                    continue
                for t in ctx.turnos(b, d):
                    comp = {"data": d, "inicio": t["inicio"], "fim": t["fim"]}
                    dias, turnos, erro = ra.montar_troca(ctx.turnos, fid, b, de, para, comp)
                    if erro or not ctx.analisar(dias, segunda)["ok"]:
                        continue
                    opcao["compensacoes"].append({
                        "data": d.isoformat(), "rotulo": ra.rotulo_dia(d), "inicio": t["inicio"], "fim": t["fim"],
                        "texto": f"{ra.rotulo_dia(d)} {ra.turno_txt(t)}", "dias": _json_dias(dias),
                        "resumo": ra.resumo_troca(a["nome"], func_b["nome"], de["data"], turnos["de"],
                                                  turnos.get("para"), d, turnos["compensa"])})
        if opcao["fecha_no_dia"] or opcao["compensacoes"]:
            colegas.append(opcao)
    setor = a["setor"]
    colegas.sort(key=lambda c: (not c["fecha_no_dia"], c["setor"] != setor, c["nome"]))
    return colegas


def _json_dias(dias):
    return [{**x, "data": x["data"].isoformat()} for x in dias]


def ler_troca(dados):
    """{"funcionario_id", "de": {data, inicio, fim}, "para"?: {inicio, fim}, "colega_id"?, "compensa"?: {data, inicio, fim}}."""
    t = dados.get("troca") if isinstance(dados.get("troca"), dict) else dados
    fid = int(t["funcionario_id"])
    de = _slot(t["de"])
    para = _slot(t["para"], de["data"]) if t.get("para") else None
    comp = _slot(t["compensa"]) if t.get("compensa") else None
    colega = int(t["colega_id"]) if t.get("colega_id") not in (None, "") else None
    if de["data"].weekday() >= ra.DIAS_UTEIS:
        raise ValueError
    return fid, de, para, colega, comp


# ---------- Telas ----------

def _para_formulario(turnos) -> dict:
    """Turnos efetivos de um dia -> campos da tela de editar horário (entrada, saída, almoço)."""
    if not turnos:
        return {}
    if len(turnos) == 1:
        t = turnos[0]
        return {"entrada": t["inicio"], "saida": t["fim"], "almoco_inicio": t.get("almoco_inicio") or "",
                "almoco_fim": t.get("almoco_fim") or ""}
    # Vários turnos (vindos de uma troca): do primeiro início ao último fim; o intervalo entre os dois
    # primeiros vira o almoço.
    primeiro, ultimo = turnos[0], turnos[-1]
    intervalo = primeiro["fim"] < turnos[1]["inicio"]
    return {"entrada": primeiro["inicio"], "saida": ultimo["fim"],
            "almoco_inicio": primeiro["fim"] if intervalo else "", "almoco_fim": turnos[1]["inicio"] if intervalo else ""}


@bp.get("")
@login_obrigatorio
def tela():
    # Só estagiários e contratados têm ajuste de horário (PSS não aparece na lista).
    funcs = {i: f for i, f in carregar_funcionarios().items() if ra.pode_ajustar(f["vinculo"])}
    try:
        fid = int(request.args.get("fid", "0"))
    except ValueError:
        fid = 0
    if fid not in funcs:
        fid = next(iter(funcs), 0)
    try:
        ref = date.fromisoformat(request.args.get("data", ""))
    except ValueError:
        ref = regras.hoje()
    segunda = ra.segunda_da_semana(ref)
    busca = " ".join(request.args.get("busca", "").split())[:TAM_BUSCA]
    contexto = {"funcs": funcs, "fid": fid, "segunda": segunda, "anterior": segunda - timedelta(days=7),
                "proxima": segunda + timedelta(days=7), "sexta": segunda + timedelta(days=4),
                "pedidos": listar_pedidos(busca), "busca": busca, "chave": chave_usuario(g.usuario), "ra": ra, "rh": rh,
                "dias_semana": regras.DIAS_SEMANA}
    if fid:
        semana = semana_de(fid, segunda)
        f = funcs[fid]
        contexto.update(
            semana=semana, f={"id": fid, "nome": f["nome"], "cargo": f["cargo"], "setor": f["setor"]},
            vinculo=f["vinculo"], atuais={i: _para_formulario(d["turnos"]) for i, d in enumerate(semana["dias"]) if d["turnos"]},
            origens={i: d["origem"] for i, d in enumerate(semana["dias"])}, carga=semana["total"], erros_por_dia={})
    return render_template("ajustes.html", **contexto)


@bp.post("/simular")
@login_obrigatorio
def simular():
    """Mostra como a semana ficaria, SEM gravar nada. Usado a cada mudança na tela."""
    dados = request.get_json(silent=True) or {}
    tipo, _, dias, erros = ler_pedido(dados)
    mostrar = [int(x) for x in dados.get("mostrar", []) if str(x).isdigit()][:2]
    ctx = Contexto()
    r = ctx.analisar(dias, _semana_foco(dados), mostrar=mostrar)
    if not dias:
        erros = [e for e in erros if e != "Nenhum dia foi alterado."]
    r["erros"] = erros + ctx.erros_vinculo(tipo, dias) + r["erros"]
    r["ok"] = not r["erros"] and bool(dias)
    return jsonify(r)


@bp.post("/troca/opcoes")
@login_obrigatorio
def troca_opcoes():
    """Passos 2 e 3 da troca: os colegas possíveis e, para cada um, se fecha no mesmo dia ou as compensações."""
    try:
        fid, de, para, _, _ = ler_troca(request.get_json(silent=True) or {})
    except (KeyError, TypeError, ValueError):
        return jsonify({"erro": "Escolha o dia e o horário."}), 400
    return jsonify({"colegas": opcoes_troca(Contexto(), fid, de, para)})


def _gravar(tipo, motivo, resumo, dias):
    with db.transacao():
        aid = db.inserir(
            "INSERT INTO ajustes_horario (tipo, motivo, status, criado_por, criado_por_nome, criado_em, resumo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tipo, motivo, "PENDENTE", chave_usuario(g.usuario), g.usuario["nome"],
             seguranca.para_texto(seguranca.agora_utc()), resumo))
        for x in dias:
            for t in x["turnos"] or [ra.turno(None, None)]:
                db.inserir("INSERT INTO horario_excecoes (ajuste_id, funcionario_id, data, inicio, fim, almoco_inicio, "
                           "almoco_fim) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (aid, x["funcionario_id"], x["data"].isoformat(), t["inicio"], t["fim"],
                            t.get("almoco_inicio"), t.get("almoco_fim")))
    envolvidos = sorted({x["funcionario_id"] for x in dias})
    auditar("ajuste_criado", alvo=f"funcionario:{envolvidos[0]}", detalhe=f"ajuste {aid} ({ra.TIPOS[tipo]})")
    flash("Pedido enviado. Aguardando aprovação.", "ok")
    return jsonify({"ok": True, "id": aid, "redirect": url_for("ajustes.detalhe", aid=aid)})


@bp.post("")
@login_obrigatorio
def salvar():
    """Grava o pedido como PENDENTE, com as mesmas validações da simulação (motivo obrigatório).

    "Trocar horário": os dias mudados vêm da tela. "Trocar com colega": a tela manda só as escolhas
    (de, para, colega, compensação) e o servidor monta os dias de novo, sem confiar no navegador."""
    dados = request.get_json(silent=True) or {}
    motivo = limpar_texto(dados.get("motivo"), ra.TAM_MOTIVO)
    erros = [] if motivo else ["Escreva o motivo (ex.: prova)."]
    if len(motivo) > ra.TAM_MOTIVO:
        erros.append(f"O motivo pode ter até {ra.TAM_MOTIVO} caracteres.")
    ctx = Contexto()
    if dados.get("tipo") == "TROCA_COLEGA":
        try:
            fid, de, para, colega, comp = ler_troca(dados)
        except (KeyError, TypeError, ValueError):
            return jsonify({"ok": False, "erros": ["Pedido inválido."]}), 400
        if fid not in ctx.funcs or colega not in ctx.funcs or colega == fid:
            return jsonify({"ok": False, "erros": ["Escolha um colega."]}), 400
        erros += ra.validar_vinculos("TROCA_COLEGA", [(ctx.funcs[i]["nome"], ctx.funcs[i]["vinculo"]) for i in (fid, colega)])
        if erros:
            return jsonify({"ok": False, "erros": erros}), 400
        dias, turnos, erro = ra.montar_troca(ctx.turnos, fid, colega, de, para, comp)
        erros += [erro] if erro else ctx.analisar(dias, ra.segunda_da_semana(de["data"]))["erros"]
        if erros:
            return jsonify({"ok": False, "erros": erros}), 400
        resumo = ra.resumo_troca(ctx.funcs[fid]["nome"], ctx.funcs[colega]["nome"], de["data"], turnos["de"],
                                 turnos.get("para"), comp and comp["data"], turnos.get("compensa"))
        return _gravar("TROCA_COLEGA", motivo, resumo, dias)

    tipo, _, dias, erros_pedido = ler_pedido(dados)
    erros += erros_pedido
    if tipo != "TROCAR_HORARIO":
        erros.append("Pedido inválido.")
    if not erros:
        erros = ctx.erros_vinculo(tipo, dias) or ctx.analisar(dias, _semana_foco(dados))["erros"]
    if erros:
        return jsonify({"ok": False, "erros": erros}), 400
    fid = dias[0]["funcionario_id"]
    mudancas = [(x["data"], ctx.turnos(fid, x["data"]), x["turnos"]) for x in sorted(dias, key=lambda x: x["data"])]
    return _gravar(tipo, motivo, ra.resumo_horario(ctx.funcs[fid]["nome"], mudancas), dias)


@bp.get("/<int:aid>")
@login_obrigatorio
def detalhe(aid):
    """O pedido: resumo, quem criou, quando, motivo, situação, motivo da recusa e as grades antes/depois."""
    p = _pedido_ou_404(aid)
    nomes = nomes_dos_funcionarios()
    preparar_pedido(p, nomes)
    dias = dias_do_ajuste(aid)
    grades = []
    if dias:
        ctx = Contexto(ajuste_id=aid)
        segunda = ra.segunda_da_semana(min(x["data"] for x in dias))
        envolvidos = sorted({x["funcionario_id"] for x in dias})
        antes = {x["id"]: x for x in ctx.analisar([], segunda, mostrar=envolvidos)["funcionarios"]}
        depois = {x["id"]: x for x in ctx.analisar(dias, segunda, mostrar=envolvidos)["funcionarios"]}
        for fid in envolvidos:
            if fid in antes:
                grades.append({"nome": antes[fid]["nome"], "id": fid,
                               "antes": next(s for s in antes[fid]["semanas"] if s["segunda"] == segunda.isoformat()),
                               "depois": next(s for s in depois[fid]["semanas"] if s["segunda"] == segunda.isoformat())})
    return render_template("ajuste_detalhe.html", p=p, grades=grades, chave=chave_usuario(g.usuario))


def _pedido_ou_404(aid):
    p = db.consultar_um("SELECT * FROM ajustes_horario WHERE id = ?", (aid,))
    if not p:
        abort(404)
    return p


def _pedido_pendente(aid):
    p = _pedido_ou_404(aid)
    if p["status"] != "PENDENTE":
        flash(f"Este pedido já está {ra.STATUS.get(p['status'], p['status']).lower()}.", "erro")
        return p, False
    return p, True


def _decidir(aid, status, motivo_recusa=None):
    db.executar("UPDATE ajustes_horario SET status = ?, decidido_por = ?, decidido_por_nome = ?, decidido_em = ?, "
                "motivo_recusa = ? WHERE id = ? AND status = ?",
                (status, chave_usuario(g.usuario), g.usuario["nome"], seguranca.para_texto(seguranca.agora_utc()),
                 motivo_recusa, aid, "PENDENTE"))


def _voltar(aid):
    return redirect(url_for("ajustes.detalhe", aid=aid))


@bp.post("/<int:aid>/aprovar")
@admin_obrigatorio
def aprovar(aid):
    p, pendente = _pedido_pendente(aid)
    if pendente:
        # A semana (ou o cargo de alguém) pode ter mudado desde o pedido: valida tudo de novo.
        ctx, dias = Contexto(ajuste_id=aid), dias_do_ajuste(aid)
        erros = ctx.erros_vinculo(p["tipo"], dias) or ctx.analisar(dias)["erros"]
        if erros:
            flash("Não dá para aprovar: " + " ".join(erros), "erro")
        else:
            with db.transacao():
                _decidir(aid, "APROVADO")
            auditar("ajuste_aprovado", detalhe=f"ajuste {aid}")
            flash("Ajuste aprovado. O horário daqueles dias já mudou.", "ok")
    return _voltar(aid)


@bp.post("/<int:aid>/recusar")
@admin_obrigatorio
def recusar(aid):
    _, pendente = _pedido_pendente(aid)
    if pendente:
        motivo = limpar_texto(request.form.get("motivo_recusa"), TAM_MOTIVO_RECUSA)[:TAM_MOTIVO_RECUSA] or None
        _decidir(aid, "RECUSADO", motivo)
        auditar("ajuste_recusado", detalhe=f"ajuste {aid}")
        flash("Pedido recusado.", "ok")
    return _voltar(aid)


@bp.post("/<int:aid>/cancelar")
@login_obrigatorio
def cancelar(aid):
    """Quem criou o pedido (admin ou visualizador) cancela enquanto ele estiver pendente."""
    p = _pedido_ou_404(aid)
    if p["criado_por"] != chave_usuario(g.usuario):
        abort(403)
    _, pendente = _pedido_pendente(aid)
    if pendente:
        _decidir(aid, "CANCELADO")
        auditar("ajuste_cancelado", detalhe=f"ajuste {aid}")
        flash("Pedido cancelado.", "ok")
    return _voltar(aid)
