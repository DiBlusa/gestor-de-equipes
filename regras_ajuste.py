"""Ajuste de horário: semana efetiva, saldo da semana, choque e troca com colega (funções puras, sem banco).

Duas camadas:
- Escala base: o horário fixo de segunda a sexta (tabela horarios; regras de almoço em regras_horario.py).
- Ajustes: exceções por data. Para uma data, valem as exceções do ajuste de MAIOR PRIORIDADE que tenha
  aquela data para o funcionário (o ajuste em análise > o aprovado mais recente); senão, a escala base.
  Assim a semana seguinte volta sozinha para a base e o histórico fica guardado.

Regras (as únicas):
1. Saldo da semana = horas efetivas da semana - carga contratada = 0. A carga contratada é a carga da
   escala base (regras_horario.carga_semanal).
2. Na troca, os dois funcionários precisam fechar a semana.
3. Sem choque: turnos do mesmo dia não se sobrepõem, e cada turno (e o almoço dele) tem início antes do fim.
4. Estagiário: todo dia trabalhado que o ajuste muda tem exatamente 4h ou 8h (folga continua valendo).
   Os dias que o ajuste não mexe ficam como estão na escala base.
5. Só estagiário e contratado têm ajuste de horário (PSS não). A troca com colega é só entre o mesmo vínculo:
   estagiário com estagiário, contratado com contratado.
Na troca no mesmo dia, os dois horários trocados têm a mesma duração (sem compensação em outro dia).

Um turno é {"inicio", "fim", "almoco_inicio", "almoco_fim"} (horários "HH:MM"; almoço opcional, dentro do turno).
Horas de um turno: fim - início, menos o almoço para quem desconta almoço (PSS/Contratado); o estagiário
não desconta, como na escala base. Dias sem ajuste usam regras_horario.minutos_trabalhados (a mesma conta da carga).
Uma exceção gravada é {"ajuste_id", "funcionario_id", "data", "inicio", "fim", "almoco_inicio", "almoco_fim"}
(inicio/fim vazios = folga).
"""
from datetime import date, timedelta

import regras_horario as rh

TIPOS = {"TROCAR_HORARIO": "Trocar horário", "TROCA_COLEGA": "Trocar com colega"}
# Pedidos de testes antigos (banco local) aparecem com o nome novo equivalente; nada é apagado.
TIPOS_ANTIGOS = {"REMANEJAR": "TROCAR_HORARIO", "ESPECIAL": "TROCAR_HORARIO", "TROCA": "TROCA_COLEGA"}
MINUTOS_DIA_ESTAGIARIO = (240, 480)   # estagiário: o dia trabalhado tem 4h ou 8h
# Vínculos (regras_horario.vinculo) que podem ter ajuste de horário: estagiário e contratado ("Cargo"). PSS não.
VINCULOS_COM_AJUSTE = {"Estágio": "estagiário", "Cargo": "contratado"}
STATUS = {"PENDENTE": "Aguardando aprovação", "APROVADO": "Aprovado", "RECUSADO": "Recusado",
          "CANCELADO": "Cancelado"}
DIAS_UTEIS = 5                 # segunda a sexta, como a escala base
MAX_DIAS_POR_AJUSTE = 20       # dias (funcionário + data) num pedido
MAX_TURNOS_POR_DIA = 4
TAM_MOTIVO = 200
ABREV = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


# ---------- Utilitários ----------

def segunda_da_semana(d: date) -> date:
    return d - timedelta(days=d.weekday())


def horas_txt(minutos: int) -> str:
    """1200 -> '20h'; 90 -> '1h30'."""
    h, m = divmod(abs(minutos), 60)
    return f"{h}h" + (f"{m:02d}" if m else "")


def rotulo_dia(d: date) -> str:
    return f"{ABREV[d.weekday()]} {d.strftime('%d/%m')}"


def turno(inicio, fim, almoco_inicio=None, almoco_fim=None) -> dict:
    return {"inicio": inicio, "fim": fim, "almoco_inicio": almoco_inicio or None, "almoco_fim": almoco_fim or None}


def turno_txt(t) -> str:
    """'09:00–17:00 (almoço 12:00–13:00)'."""
    texto = f"{t['inicio']}–{t['fim']}"
    return texto + (f" (almoço {t['almoco_inicio']}–{t['almoco_fim']})" if t.get("almoco_inicio") else "")


def turnos_txt(turnos) -> str:
    return ", ".join(turno_txt(t) for t in turnos) or "folga"


def tipo_atual(tipo) -> str:
    """O tipo com o nome atual (pedidos antigos: REMANEJAR/ESPECIAL -> TROCAR_HORARIO, TROCA -> TROCA_COLEGA)."""
    return TIPOS_ANTIGOS.get(tipo, tipo)


def nome_tipo(tipo) -> str:
    return TIPOS.get(tipo_atual(tipo), tipo)


def duracao(t) -> int:
    """Minutos do início ao fim do turno (sem olhar o almoço)."""
    return rh.minutos(t["fim"]) - rh.minutos(t["inicio"])


def mesmo_turno(a, b) -> bool:
    return a["inicio"] == b["inicio"] and a["fim"] == b["fim"]


def turnos_da_base(h) -> list[dict]:
    """O dia da escala base como um turno (com o almoço dentro), igual à tela de editar horário."""
    if not (h and h.get("entrada") and h.get("saida")):
        return []
    return [turno(h["entrada"], h["saida"], h.get("almoco_inicio"), h.get("almoco_fim"))]


def minutos_turno(vinculo, t) -> int:
    total = rh.minutos(t["fim"]) - rh.minutos(t["inicio"])
    if rh.DESCONTA_ALMOCO.get(vinculo) and t.get("almoco_inicio") and t.get("almoco_fim"):
        total -= rh.minutos(t["almoco_fim"]) - rh.minutos(t["almoco_inicio"])
    return max(total, 0)


def minutos_turnos(vinculo, turnos) -> int:
    return sum(minutos_turno(vinculo, t) for t in turnos)


def carga_contratada(vinculo, base: dict) -> int:
    """base: {dia_semana: linha de horarios}."""
    return rh.carga_semanal(vinculo, list(base.values()))


def sobrepoe(a, b) -> bool:
    return rh.minutos(a["inicio"]) < rh.minutos(b["fim"]) and rh.minutos(b["inicio"]) < rh.minutos(a["fim"])


# ---------- Semana efetiva ----------

def excecoes_vigentes(excecoes, prioridade) -> dict:
    """{data: (ajuste_id, [turnos])} com as exceções que valem em cada data (um funcionário).

    prioridade(ajuste_id) -> valor comparável: maior vence (o ajuste em análise, depois o aprovado mais recente)."""
    por_data = {}
    for e in excecoes:
        por_data.setdefault(e["data"], {}).setdefault(e["ajuste_id"], []).append(e)
    vigentes = {}
    for d, por_ajuste in por_data.items():
        aid = max(por_ajuste, key=prioridade)
        turnos = [turno(e["inicio"], e["fim"], e.get("almoco_inicio"), e.get("almoco_fim"))
                  for e in por_ajuste[aid] if e["inicio"] and e["fim"]]
        vigentes[d] = (aid, sorted(turnos, key=lambda t: t["inicio"]))
    return vigentes


def turnos_no_dia(vinculo, base: dict, vigentes: dict, d: date) -> list[dict]:
    return vigentes[d][1] if d in vigentes else turnos_da_base(base.get(d.weekday()))


def semana_efetiva(vinculo, base: dict, vigentes: dict, segunda: date, alterados=frozenset()) -> dict:
    """A semana (segunda a sexta) de um funcionário: cada dia com turnos, origem e horas, o total,
    a carga contratada e o saldo. alterados: datas mexidas pelo ajuste em análise (a tela destaca)."""
    dias = []
    for i in range(DIAS_UTEIS):
        d = segunda + timedelta(days=i)
        if d in vigentes:
            aid, turnos = vigentes[d]
            minutos, origem = minutos_turnos(vinculo, turnos), "ajuste"
        else:
            h = base.get(i)
            aid, turnos, origem = None, turnos_da_base(h), "base"
            minutos = rh.minutos_trabalhados(vinculo, h["entrada"], h["saida"], h.get("almoco_inicio"),
                                             h.get("almoco_fim")) if turnos else 0
        dias.append({"data": d.isoformat(), "rotulo": rotulo_dia(d), "origem": origem, "ajuste_id": aid,
                     "turnos": turnos, "minutos": minutos, "horas": horas_txt(minutos),
                     "alterado": d in alterados, "choque": None})
    total = sum(x["minutos"] for x in dias)
    carga = carga_contratada(vinculo, base)
    saldo = total - carga
    return {"segunda": segunda.isoformat(), "sexta": (segunda + timedelta(days=4)).isoformat(),
            "dias": dias, "total": total, "carga": carga, "saldo": saldo, "fechada": saldo == 0,
            "texto": texto_saldo(total, carga)}


def texto_saldo(total: int, carga: int) -> str:
    """'Semana: 18h / 20h — faltam 2h' ou 'Semana fechada ✓ (20h)'."""
    if total == carga:
        return f"Semana fechada ✓ ({horas_txt(carga)})"
    falta = "faltam" if total < carga else "passam"
    return f"Semana: {horas_txt(total)} / {horas_txt(carga)} — {falta} {horas_txt(abs(total - carga))}"


# ---------- Validação ----------

def validar_turnos_do_dia(d: date, turnos) -> list[str]:
    """Regra 3 num dia: início antes do fim (do turno e do almoço) e sem sobreposição."""
    erros = []
    for t in turnos:
        if rh.minutos(t["fim"]) <= rh.minutos(t["inicio"]):
            erros.append(f"{rotulo_dia(d)}: a saída ({t['fim']}) precisa ser depois da entrada ({t['inicio']}).")
            continue
        ai, af = t.get("almoco_inicio"), t.get("almoco_fim")
        if bool(ai) != bool(af):
            erros.append(f"{rotulo_dia(d)}: informe o início e o fim do almoço.")
        elif ai and not (t["inicio"] <= ai < af <= t["fim"]):
            erros.append(f"{rotulo_dia(d)}: o almoço ({ai}–{af}) precisa ficar dentro do horário.")
    validos = sorted((t for t in turnos if rh.minutos(t["fim"]) > rh.minutos(t["inicio"])), key=lambda t: t["inicio"])
    for a, b in zip(validos, validos[1:]):
        if sobrepoe(a, b):
            erros.append(f"Choque em {rotulo_dia(d)}: {b['inicio']}–{b['fim']} já está ocupado "
                         f"({a['inicio']}–{a['fim']}).")
    return erros


def pode_ajustar(vinculo) -> bool:
    return vinculo in VINCULOS_COM_AJUSTE


def troca_permitida(vinculo_a, vinculo_b) -> bool:
    """Troca com colega só entre o mesmo vínculo (estagiário com estagiário, contratado com contratado)."""
    return pode_ajustar(vinculo_a) and vinculo_a == vinculo_b


def validar_vinculos(tipo, envolvidos) -> list[str]:
    """Regra 5. envolvidos: [(nome, vínculo)] dos funcionários do pedido."""
    erros = [f"{nome}: só estagiário e contratado podem ter ajuste de horário." for nome, vinc in envolvidos
             if not pode_ajustar(vinc)]
    if not erros and tipo == "TROCA_COLEGA" and len({vinc for _, vinc in envolvidos}) > 1:
        erros.append("A troca é só entre estagiários ou entre contratados.")
    return erros


def validar_dia_estagiario(vinculo, d: date, minutos: int) -> list[str]:
    """Regra 4: dia trabalhado de estagiário com exatamente 4h ou 8h (folga = 0h vale)."""
    if vinculo != "Estágio" or minutos == 0 or minutos in MINUTOS_DIA_ESTAGIARIO:
        return []
    return [f"{rotulo_dia(d)}: Estagiário: o dia precisa ter 4h ou 8h (está com {horas_txt(minutos)})."]


def mensagem_saldo(semana) -> str:
    ini = date.fromisoformat(semana["segunda"]).strftime("%d/%m")
    fim = date.fromisoformat(semana["sexta"]).strftime("%d/%m")
    dif = semana["total"] - semana["carga"]
    if dif < 0:
        return f"Semana de {ini} a {fim}: faltam {horas_txt(-dif)} para fechar a carga de {horas_txt(semana['carga'])}."
    return f"Semana de {ini} a {fim}: passam {horas_txt(dif)} da carga de {horas_txt(semana['carga'])}."


def validar_pedido(tipo, dias, ids_funcionarios) -> list[str]:
    """Forma do pedido (antes das contas). dias: [{"funcionario_id", "data": date, "turnos": [...]}]."""
    erros = []
    if tipo not in TIPOS:
        erros.append("Escolha o tipo de ajuste.")
    if not dias:
        erros.append("Nenhum dia foi alterado.")
    if len(dias) > MAX_DIAS_POR_AJUSTE:
        erros.append(f"Um pedido pode mexer em até {MAX_DIAS_POR_AJUSTE} dias.")
    envolvidos = {x["funcionario_id"] for x in dias}
    if tipo == "TROCA_COLEGA" and len(envolvidos) != 2:
        erros.append("A troca precisa envolver exatamente dois funcionários.")
    if tipo == "TROCAR_HORARIO" and len(envolvidos) > 1:
        erros.append("Este tipo de ajuste é de um funcionário só.")
    if envolvidos - set(ids_funcionarios):
        erros.append("Funcionário não encontrado ou inativo.")
    vistos = set()
    for x in dias:
        chave = (x["funcionario_id"], x["data"])
        if chave in vistos:
            erros.append(f"{rotulo_dia(x['data'])} aparece duas vezes no pedido.")
        vistos.add(chave)
        if x["data"].weekday() >= DIAS_UTEIS:
            erros.append(f"{rotulo_dia(x['data'])}: ajustes só de segunda a sexta.")
        if len(x["turnos"]) > MAX_TURNOS_POR_DIA:
            erros.append(f"{rotulo_dia(x['data'])}: no máximo {MAX_TURNOS_POR_DIA} turnos por dia.")
    return erros


def analisar(funcionarios, excecoes_aprovadas, ajuste_id, dias_do_ajuste, prioridade, semana_foco=None) -> dict:
    """Simula um ajuste sobre as exceções aprovadas e valida as regras 1, 2 e 3.

    funcionarios: {fid: {"nome", "vinculo", "base": {dia: horario}}} (os envolvidos e os que a tela mostra).
    excecoes_aprovadas: exceções de ajustes APROVADOS desses funcionários (sem as do próprio ajuste).
    dias_do_ajuste: [{"funcionario_id", "data": date, "turnos": [...]}] (turnos vazio = folga).
    semana_foco: segunda-feira que a tela mostra (entra mesmo sem alteração nela).

    Devolve {"funcionarios": [{id, nome, semanas: [...]}], "erros": [...], "ok": bool}.
    """
    erros, resultado = [], []
    for fid, func in funcionarios.items():
        meus = [x for x in dias_do_ajuste if x["funcionario_id"] == fid]
        novas = [{"ajuste_id": ajuste_id, "funcionario_id": fid, "data": x["data"], **t}
                 for x in meus for t in (x["turnos"] or [turno(None, None)])]
        vigentes = excecoes_vigentes([e for e in excecoes_aprovadas if e["funcionario_id"] == fid] + novas, prioridade)
        alterados = frozenset(x["data"] for x in meus)
        segundas = sorted({segunda_da_semana(d) for d in alterados} | ({semana_foco} if semana_foco else set()))
        semanas = []
        for seg in segundas:
            s = semana_efetiva(func["vinculo"], func["base"], vigentes, seg, alterados)
            for dia in s["dias"]:
                if dia["alterado"]:
                    d = date.fromisoformat(dia["data"])
                    problemas = validar_turnos_do_dia(d, dia["turnos"])
                    if not problemas:
                        problemas = validar_dia_estagiario(func["vinculo"], d, dia["minutos"])
                    if problemas:
                        dia["choque"] = problemas[0].split(": ", 1)[-1]
                        erros += [f"{func['nome']} — {p}" for p in problemas]
            if any(seg <= d < seg + timedelta(days=7) for d in alterados) and not s["fechada"]:
                erros.append(f"{func['nome']} — {mensagem_saldo(s)}")
            semanas.append(s)
        resultado.append({"id": fid, "nome": func["nome"], "semanas": semanas})
    return {"funcionarios": resultado, "erros": erros, "ok": not erros}


# ---------- Trocar horário (resumo) ----------

def resumo_horario(nome, mudancas) -> str:
    """mudancas: [(data, turnos_antes, turnos_depois)]."""
    partes = [f"{rotulo_dia(d)}: {turnos_txt(antes)} → {turnos_txt(depois)}" for d, antes, depois in mudancas]
    return f"{nome} muda o horário desta semana. " + "; ".join(partes) + "."


# ---------- Trocar com colega ----------

def compativeis(colegas, data: date, inicio: str, fim: str) -> list[dict]:
    """Colegas que podem assumir o turno inicio–fim na data sem choque.

    colegas: [{"id", "nome", "setor", "turnos": [turnos efetivos do colega nessa data]}]."""
    alvo = {"inicio": inicio, "fim": fim}
    return [c for c in colegas if not any(sobrepoe(alvo, t) for t in c["turnos"])]


def montar_troca(turnos_de, a: int, b: int, de: dict, para: dict | None, compensa: dict | None):
    """Os dias que uma troca muda. Devolve (dias, turnos, erro).

    turnos_de(fid, data) -> turnos efetivos oficiais. de/para/compensa: {"data": date, "inicio", "fim"}.
    - de: o turno de A que ele deixa (B passa a fazer).
    - para (opcional): um turno de B no MESMO dia que A assume (troca no mesmo dia).
    - compensa (opcional): um turno de B em OUTRO dia que A assume para os dois fecharem a semana.
    turnos: os turnos completos encontrados ({"de", "para", "compensa"}, com o almoço), para o resumo.
    """
    dias = {}

    def dia(fid, d):
        if (fid, d) not in dias:
            dias[(fid, d)] = {"funcionario_id": fid, "data": d, "turnos": [dict(t) for t in turnos_de(fid, d)]}
        return dias[(fid, d)]

    def passar(de_quem, para_quem, d, inicio, fim):
        """Tira o turno inicio–fim de de_quem na data d e põe em para_quem. Devolve o turno (ou None)."""
        t = next((x for x in turnos_de(de_quem, d) if x["inicio"] == inicio and x["fim"] == fim), None)
        if t:
            origem = dia(de_quem, d)
            origem["turnos"] = [x for x in origem["turnos"] if not mesmo_turno(x, t)]
            destino = dia(para_quem, d)
            destino["turnos"] = sorted(destino["turnos"] + [dict(t)], key=lambda x: x["inicio"])
        return t

    turnos = {"de": passar(a, b, de["data"], de["inicio"], de["fim"])}
    if not turnos["de"]:
        return [], turnos, "O horário escolhido não existe mais. Comece de novo."
    if para:
        turnos["para"] = passar(b, a, de["data"], para["inicio"], para["fim"])
        if not turnos["para"]:
            return [], turnos, "O colega não tem esse horário neste dia."
        if duracao(turnos["para"]) != duracao(turnos["de"]):
            return [], turnos, "Na troca no mesmo dia, os dois horários precisam ter a mesma duração."
    if compensa:
        if para:
            return [], turnos, "A troca no mesmo dia não tem compensação em outro dia."
        if compensa["data"] == de["data"]:
            return [], turnos, "A compensação precisa ser em outro dia."
        turnos["compensa"] = passar(b, a, compensa["data"], compensa["inicio"], compensa["fim"])
        if not turnos["compensa"]:
            return [], turnos, "O colega não tem esse horário neste dia."
    return list(dias.values()), turnos, None


def resumo_troca(nome_a, nome_b, data_de: date, de: dict, para: dict | None, data_comp: date | None,
                 compensa: dict | None) -> str:
    """Resumo em linguagem simples, deixando claro o caso:
    A (mesmo dia): "Fulano troca seg 09:00–13:00 por seg 13:00–17:00, com Ciclano. Ciclano fica com seg 09:00–13:00."
    B (dois dias): "Fulano sai de seg 09:00–13:00. Ciclano cobre esse horário. Em troca, Fulano faz qua
                    09:00–13:00 no lugar de Ciclano."
    de/para/compensa: os turnos completos (montar_troca)."""
    dia = ABREV[data_de.weekday()].lower()
    if para:
        return (f"{nome_a} troca {dia} {turno_txt(de)} por {dia} {turno_txt(para)}, com {nome_b}. "
                f"{nome_b} fica com {dia} {turno_txt(de)}.")
    outro = ABREV[data_comp.weekday()].lower()
    return (f"{nome_a} sai de {dia} {turno_txt(de)}. {nome_b} cobre esse horário. "
            f"Em troca, {nome_a} faz {outro} {turno_txt(compensa)} no lugar de {nome_b}.")
