"""Regras de horário: almoço, carga horária e escala de almoço por setor.

Tudo aqui é função pura (sem banco e sem Flask): recebe dicionários e devolve resultados,
para testar e mudar as regras num lugar só. As telas e o PDF só chamam estas funções.

Uma "pessoa no dia" é um dicionário com:
    id, nome, cargo, setor, entrada, saida, almoco_inicio, almoco_fim
(horários em texto "HH:MM"; entrada/saída vazias = folga naquele dia).
"""
import re

# ---------- Configuração ----------

JANELA_ALMOCO = ("11:00", "15:30")      # todo almoço começa e termina dentro dela
ALMOCO_PSS_CARGO_MIN = 60
ALMOCO_ESTAGIO_MIN = 30
LIMITE_MEIO_PERIODO_ESTAGIO_H = 4
DESCONTA_ALMOCO = {"PSS": True, "Cargo": True, "Estágio": False}
# Mínimo de pessoas atendendo (trabalhando e fora do almoço) em cada faixa da janela, por setor.
MIN_ATENDENDO_POR_SETOR = {"Administrativo": 1, "Atendimento": 4, "Financeiro": 2}
TURMA_MIN, TURMA_MAX = 2, 3             # tamanho das turmas que saem juntas na sugestão
PASSO_MIN = 30                          # grade de horários da sugestão (11:00, 11:30, 12:00...)

# O vínculo vem do cargo do cadastro (lista fechada em rotas/funcionarios.py).
CARGO_PARA_VINCULO = {"Estagiário": "Estágio", "PSS": "PSS", "Contratado": "Cargo"}

HORA_VALIDA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ---------- Utilitários ----------

def minutos(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def hhmm(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def formatar_duracao(total: int) -> str:
    """480 -> '8h 00min'."""
    return f"{total // 60}h {total % 60:02d}min"


def vinculo(cargo) -> str | None:
    return CARGO_PARA_VINCULO.get((cargo or "").strip())


def faixas() -> list[int]:
    """Início (em minutos) de cada faixa de PASSO_MIN da janela: 11:00, 11:30, ..., 15:00."""
    ini, fim = minutos(JANELA_ALMOCO[0]), minutos(JANELA_ALMOCO[1])
    return list(range(ini, fim - PASSO_MIN + 1, PASSO_MIN))


def _tem_expediente(p) -> bool:
    return bool(p.get("entrada") and p.get("saida"))


def almoco_exigido(vinc, entrada, saida) -> int:
    """Duração obrigatória do almoço no dia (0 = sem almoço)."""
    if not (entrada and saida) or vinc is None:
        return 0
    if vinc == "Estágio":
        dobra = minutos(saida) - minutos(entrada) > LIMITE_MEIO_PERIODO_ESTAGIO_H * 60
        return ALMOCO_ESTAGIO_MIN if dobra else 0
    return ALMOCO_PSS_CARGO_MIN


# ---------- Carga horária ----------

def minutos_trabalhados(vinc, entrada, saida, almoco_inicio=None, almoco_fim=None) -> int:
    """Minutos trabalhados no dia. PSS/Cargo descontam o almoço; estagiário não."""
    valido = lambda v: bool(v and HORA_VALIDA.match(v))  # noqa: E731 (form com erro volta para a tela)
    if not (valido(entrada) and valido(saida)) or saida <= entrada:
        return 0
    total = minutos(saida) - minutos(entrada)
    if DESCONTA_ALMOCO.get(vinc):
        if valido(almoco_inicio) and valido(almoco_fim) and almoco_fim > almoco_inicio:
            total -= minutos(almoco_fim) - minutos(almoco_inicio)
        else:
            total -= almoco_exigido(vinc, entrada, saida)  # almoço ainda não informado: desconta o obrigatório
    return max(total, 0)


def carga_semanal(vinc, dias) -> int:
    """dias: lista de dicionários (entrada, saida, almoco_inicio, almoco_fim), um por dia trabalhado."""
    return sum(minutos_trabalhados(vinc, d.get("entrada"), d.get("saida"),
                                   d.get("almoco_inicio"), d.get("almoco_fim")) for d in dias)


# ---------- Validação de um dia ----------

def validar_dia(vinc, entrada, saida, almoco_inicio, almoco_fim) -> list[str]:
    """Erros do dia (lista vazia = válido). Campos vazios = '' ou None."""
    entrada, saida = entrada or "", saida or ""
    almoco_inicio, almoco_fim = almoco_inicio or "", almoco_fim or ""
    if not entrada and not saida:
        return ["sem expediente não pode ter almoço."] if (almoco_inicio or almoco_fim) else []
    if not (HORA_VALIDA.match(entrada) and HORA_VALIDA.match(saida)):
        return ["informe entrada e saída no formato HH:MM."]
    if saida <= entrada:
        return ["a saída precisa ser depois da entrada."]
    if vinc is None:
        return ["o cargo do funcionário não está na lista (Estagiário, PSS ou Contratado). Corrija o cadastro."]
    if bool(almoco_inicio) != bool(almoco_fim):
        return ["informe o início e o fim do almoço."]
    exigido = almoco_exigido(vinc, entrada, saida)
    if not almoco_inicio:
        if not exigido:
            return []
        if vinc == "Estágio":
            return [f"estagiário com mais de {LIMITE_MEIO_PERIODO_ESTAGIO_H}h no dia precisa de "
                    f"{ALMOCO_ESTAGIO_MIN} min de almoço."]
        return [f"{vinc} precisa de {ALMOCO_PSS_CARGO_MIN} min de almoço."]
    if not exigido:
        return [f"estagiário com até {LIMITE_MEIO_PERIODO_ESTAGIO_H}h no dia não tem almoço."]
    if not (HORA_VALIDA.match(almoco_inicio) and HORA_VALIDA.match(almoco_fim)):
        return ["informe o almoço no formato HH:MM."]
    erros = []
    duracao = minutos(almoco_fim) - minutos(almoco_inicio)
    if duracao != exigido:
        erros.append(f"o almoço deve ter exatamente {exigido} min (informado: {max(duracao, 0)} min).")
    if almoco_inicio < entrada or almoco_fim > saida:
        erros.append("o almoço precisa estar dentro do expediente.")
    if almoco_inicio < JANELA_ALMOCO[0] or almoco_fim > JANELA_ALMOCO[1]:
        erros.append(f"o almoço precisa ficar entre {JANELA_ALMOCO[0]} e {JANELA_ALMOCO[1]}.")
    return erros


# ---------- Cobertura do atendimento ----------

def atendendo(p, inicio_faixa: int) -> bool:
    """A pessoa trabalha a faixa inteira e não está almoçando em nenhum momento dela."""
    if not _tem_expediente(p):
        return False
    fim_faixa = inicio_faixa + PASSO_MIN
    if minutos(p["entrada"]) > inicio_faixa or minutos(p["saida"]) < fim_faixa:
        return False
    ai, af = p.get("almoco_inicio"), p.get("almoco_fim")
    return not (ai and af and minutos(ai) < fim_faixa and minutos(af) > inicio_faixa)


def almocando(p, inicio_faixa: int) -> bool:
    ai, af = p.get("almoco_inicio"), p.get("almoco_fim")
    return bool(ai and af and minutos(ai) < inicio_faixa + PASSO_MIN and minutos(af) > inicio_faixa)


def setor_valido(p) -> bool:
    return (p.get("setor") or "") in MIN_ATENDENDO_POR_SETOR


def cobertura(pessoas) -> dict:
    """Quem está atendendo em cada faixa, por setor.

    Devolve {setor: {"minimo": M, "faixas": [{"inicio": "11:30", "atendendo": N, "ok": bool}, ...],
                     "ok": bool}} para todos os setores de MIN_ATENDENDO_POR_SETOR.
    Pessoas sem setor (ou com setor fora da lista) não contam.
    """
    resultado = {}
    for setor, minimo in MIN_ATENDENDO_POR_SETOR.items():
        do_setor = [p for p in pessoas if p.get("setor") == setor]
        linhas = []
        for t in faixas():
            n = sum(1 for p in do_setor if atendendo(p, t))
            linhas.append({"inicio": hhmm(t), "atendendo": n, "ok": n >= minimo})
        resultado[setor] = {"minimo": minimo, "faixas": linhas, "ok": all(l["ok"] for l in linhas)}
    return resultado


def alertas_de_cobertura(pessoas, nome_dia: str) -> list[str]:
    """Mensagens prontas para a tela: um alerta por setor abaixo do mínimo no dia."""
    alertas = []
    for setor, c in cobertura(pessoas).items():
        ruins = [f for f in c["faixas"] if not f["ok"]]
        if ruins:
            pior = min(f["atendendo"] for f in ruins)
            horas = ", ".join(f["inicio"] for f in ruins)
            alertas.append(f"{setor} na {nome_dia.lower()}: abaixo do mínimo de {c['minimo']} às {horas} "
                           f"(sobra{'' if pior == 1 else 'm'} {pior} atendendo).")
    return alertas


# ---------- Sugestão automática de escala ----------

def sugerir_almocos(pessoas, nome_dia: str = "") -> tuple[dict, list[str]]:
    """Sugere os almoços do dia. Devolve ({id: (inicio, fim)}, avisos).

    Lógica (simples e determinística), setor por setor:
    1. Quem precisa de almoço é ordenado por (entrada, nome, id).
    2. "Capacidade" = quantos podem almoçar ao mesmo tempo sem o setor ficar abaixo do
       mínimo (o menor valor entre as faixas da janela), limitada a TURMA_MAX.
    3. As pessoas são divididas em turmas de tamanho parecido, até essa capacidade.
    4. Cada turma recebe uma posição-alvo espalhada pela janela e fica no início válido
       (grade de PASSO_MIN, dentro do expediente de todos) mais perto desse alvo que
       mantenha o mínimo em todas as faixas. Se não houver, a turma é dividida.
    5. Turma de 1 que não cabe sem quebrar o mínimo fica no melhor horário possível,
       desde que o setor não fique vazio; se nem isso der, fica sem sugestão. Tudo com aviso.
    Pessoas sem setor válido recebem almoço espalhado, sem regra de cobertura.
    """
    dia = nome_dia.lower()
    sugestao, avisos = {}, []
    trabalham = [dict(p, almoco_inicio=None, almoco_fim=None) for p in pessoas if _tem_expediente(p)]
    for p in trabalham:
        if vinculo(p.get("cargo")) is None:
            avisos.append(f"{p['nome']}: cargo fora da lista; almoço não sugerido.")
        if not setor_valido(p):
            avisos.append(f"{p['nome']}: sem setor válido; não conta na cobertura.")

    grupos = {setor: [p for p in trabalham if p.get("setor") == setor] for setor in MIN_ATENDENDO_POR_SETOR}
    grupos[None] = [p for p in trabalham if not setor_valido(p)]
    for setor, grupo in grupos.items():
        minimo = MIN_ATENDENDO_POR_SETOR.get(setor, 0)
        _sugerir_setor(grupo, setor, minimo, dia, sugestao, avisos)
    return sugestao, avisos


def _inicio_valido(p, inicio: int) -> bool:
    duracao = almoco_exigido(vinculo(p.get("cargo")), p["entrada"], p["saida"])
    return (inicio >= minutos(p["entrada"]) and inicio + duracao <= minutos(p["saida"])
            and inicio + duracao <= minutos(JANELA_ALMOCO[1]))


def _aplicar(turma, inicio: int):
    for p in turma:
        duracao = almoco_exigido(vinculo(p.get("cargo")), p["entrada"], p["saida"])
        p["almoco_inicio"], p["almoco_fim"] = hhmm(inicio), hhmm(inicio + duracao)


def _pior_folga(grupo, minimo: int) -> int:
    """Menor (atendendo - mínimo) entre as faixas da janela."""
    return min(sum(1 for p in grupo if atendendo(p, t)) for t in faixas()) - minimo


def _menor_atendendo(grupo) -> int:
    return min(sum(1 for p in grupo if atendendo(p, t)) for t in faixas())


def _tamanhos(n: int, limite: int) -> list[int]:
    """Divide n pessoas em turmas de tamanho parecido, nenhuma maior que o limite (5, 3 -> [3, 2])."""
    qtd = -(-n // limite)
    return [n // qtd + (1 if i < n % qtd else 0) for i in range(qtd)]


def _sugerir_setor(grupo, setor, minimo, dia, sugestao, avisos):
    precisam = sorted((p for p in grupo if almoco_exigido(vinculo(p.get("cargo")), p["entrada"], p["saida"])),
                      key=lambda p: (p["entrada"], p["nome"], p["id"]))
    if not precisam:
        return
    nome = setor or "Sem setor"
    janela_ini, janela_fim = minutos(JANELA_ALMOCO[0]), minutos(JANELA_ALMOCO[1])

    # 2. Capacidade: quantos podem sair juntos sem quebrar o mínimo (com ninguém almoçando ainda).
    folga = TURMA_MAX if setor is None else _pior_folga(grupo, minimo)
    capacidade = max(1, min(TURMA_MAX, folga))
    motivo = None
    if setor is not None and folga < TURMA_MIN and len(precisam) >= TURMA_MIN:
        gente = f"{len(grupo)} pessoa{'s' if len(grupo) != 1 else ''} e mínimo de {minimo}"
        motivo = (f"{nome} na {dia}: {gente}, só 1 pode almoçar por vez" if folga == 1 else
                  f"{nome} na {dia}: {gente}, qualquer almoço deixa o setor abaixo do mínimo")

    # 3. Turmas de tamanho parecido, na ordem de entrada.
    turmas, i = [], 0
    for tam in _tamanhos(len(precisam), capacidade):
        turmas.append(precisam[i:i + tam])
        i += tam

    # 4. Posições-alvo espalhadas pela janela (centro de cada fatia), na grade de PASSO_MIN.
    fila = []
    for n, turma in enumerate(turmas):
        dur = max(almoco_exigido(vinculo(p.get("cargo")), p["entrada"], p["saida"]) for p in turma)
        centro = janela_ini + (janela_fim - janela_ini) * (2 * n + 1) // (2 * len(turmas))
        alvo = janela_ini + round((centro - dur / 2 - janela_ini) / PASSO_MIN) * PASSO_MIN
        fila.append((turma, alvo))

    colocadas, forcados, sem_lugar = [], [], []
    while fila:
        turma, alvo = fila.pop(0)
        inicios = [t for t in range(janela_ini, janela_fim, PASSO_MIN) if all(_inicio_valido(p, t) for p in turma)]
        inicios.sort(key=lambda t: (abs(t - alvo), t))
        escolhido = None
        for t in inicios:
            _aplicar(turma, t)
            if setor is None or _pior_folga(grupo, minimo) >= 0:
                escolhido = t
                break
            _aplicar_vazio(turma)
        if escolhido is not None:
            colocadas.append(len(turma))
            continue
        if len(turma) > 1:  # divide a turma e tenta de novo com as metades
            meio = len(turma) // 2
            fila[0:0] = [(turma[:meio], alvo), (turma[meio:], alvo + PASSO_MIN)]
            continue
        # 5. Turma de 1 sem horário que respeite o mínimo: melhor esforço sem esvaziar o setor.
        p = turma[0]
        melhor = None
        for t in inicios:
            _aplicar(turma, t)
            nota = (_menor_atendendo(grupo), _pior_folga(grupo, minimo))
            if nota[0] >= 1 and (melhor is None or nota > melhor[0]):
                melhor = (nota, t)
            _aplicar_vazio(turma)
        if melhor is None:
            sem_lugar.append(p["nome"] if inicios else f"{p['nome']} (o expediente não permite almoço na janela)")
        else:
            _aplicar(turma, melhor[1])
            forcados.append(f"{p['nome']} às {hhmm(melhor[1])}")

    # Avisos: um por setor, explicando o motivo.
    if forcados or sem_lugar:
        texto = (motivo or f"{nome} na {dia}: gente de menos para o mínimo de {minimo}") + \
            "; não cabe todo mundo na janela."
        if forcados:
            texto += f" Almoço com o setor abaixo do mínimo: {', '.join(forcados)}."
        if sem_lugar:
            texto += f" Sem almoço sugerido (o setor ficaria vazio): {', '.join(sem_lugar)}."
        avisos.append(texto)
    elif motivo:
        avisos.append(motivo + "; as turmas ficaram com 1 pessoa.")
    elif setor is not None and len(precisam) > 1 and 1 in colocadas:
        avisos.append(f"{nome} na {dia}: uma turma ficou com 1 pessoa para manter o mínimo de {minimo}.")
    for p in precisam:
        if p["almoco_inicio"]:
            sugestao[p["id"]] = (p["almoco_inicio"], p["almoco_fim"])


def _aplicar_vazio(turma):
    for p in turma:
        p["almoco_inicio"] = p["almoco_fim"] = None
