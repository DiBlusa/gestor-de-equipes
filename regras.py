"""Regras de negócio (as mesmas da planilha "Contratos e Férias").

Férias (o saldo acumulado entre contratos fica em regras_ferias.py):
- Cada contrato do funcionário fica na tabela contratos; o atual é o de maior número e tem as
  mesmas datas de funcionarios.inicio_contrato/fim_contrato (sincronizar_ferias mantém igual).
- Todo funcionário ativo tem um registro de férias (período 1) no contrato atual.
- As férias ficam nos últimos 30 dias do contrato (fim - 29 até o fim, contando os dois dias).
- Enquanto não completou 6 meses de contrato -> status "Aguardando".
- Ao completar 6 meses -> passa para "Pendente" (se ainda estava "Aguardando").
- "Prevista" e "Tirada" são definidos manualmente e nunca são sobrescritos.
- "Deseja os 15 dias": divide em dois períodos de 15 dias no fim do contrato.
- Datas editadas à mão (datas_manuais) não são recalculadas ao mudar o contrato ou
  marcar/desmarcar os 15 dias. "Restaurar datas padrão" volta ao cálculo automático.

Renovação de contrato:
- O contrato novo começa no dia seguinte ao fim do antigo e vai até a nova data (novo registro
  em contratos). Férias "Tirada" ficam no contrato antigo (contam no saldo).
- Se havia férias não tiradas, o contrato novo ganha períodos novos no fim dele (mantendo a
  divisão em 15 dias) e a contagem dos 6 meses continua do contrato antigo (inicio_aquisitivo).
  Os dias não tirados continuam no saldo, que não zera na renovação.
- Se todas as férias já foram tiradas, o contrato novo começa um ciclo novo ("Aguardando").

Contratos a vencer: o painel avisa os que vencem nos próximos DIAS_AVISO_CONTRATO dias.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import db

# Horário de Brasília: o servidor (PythonAnywhere/Cloud Run) roda em UTC.
FUSO = ZoneInfo("America/Sao_Paulo")

DIAS_AVISO_CONTRATO = 60
STATUS_FERIAS = ["Aguardando", "Pendente", "Prevista", "Tirada"]
STATUS_AUTOMATICOS = {"Aguardando", "Pendente"}
# Filtro SQL (tabela "fe" = ferias): só as férias do contrato atual. As de contratos antigos
# continuam no banco e entram no saldo (regras_ferias.py).
SO_CONTRATO_ATUAL = ("fe.contrato_id = (SELECT c.id FROM contratos c WHERE c.funcionario_id = fe.funcionario_id "
                     "ORDER BY c.numero DESC LIMIT 1)")
DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta"]
MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]


def agora() -> datetime:
    return datetime.now(FUSO)


def hoje() -> date:
    return agora().date()


def para_data(valor) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def formatar_data(valor) -> str:
    """'2026-11-29' -> '29/11/2026' (vazio se não houver data)."""
    d = para_data(valor)
    return d.strftime("%d/%m/%Y") if d else ""


def somar_meses(d: date, meses: int) -> date:
    m = d.month - 1 + meses
    ano, mes = d.year + m // 12, m % 12 + 1
    # Ajusta o dia para meses mais curtos (ex.: 31/03 - 1 mês = 28 ou 29/02).
    proximo = date(ano + (mes == 12), mes % 12 + 1, 1)
    ultimo_dia = (proximo - timedelta(days=1)).day
    return date(ano, mes, min(d.day, ultimo_dia))


def completou_6_meses(inicio_contrato: date, referencia: date | None = None) -> bool:
    return (referencia or hoje()) >= somar_meses(inicio_contrato, 6)


def inicio_das_ferias(funcionario) -> date:
    """De quando contam os 6 meses: do contrato atual ou, se as férias vieram de um contrato
    renovado, do contrato em que elas começaram (inicio_aquisitivo)."""
    return para_data(funcionario.get("inicio_aquisitivo") or funcionario["inicio_contrato"])


def status_automatico(funcionario) -> str:
    return "Pendente" if completou_6_meses(inicio_das_ferias(funcionario)) else "Aguardando"


def contrato_atual(funcionario) -> dict:
    """Contrato atual (o de maior número). Cria o nº 1 se não houver e acerta as datas pelas
    de funcionarios (editar o cadastro muda o contrato atual)."""
    ini, fim = para_data(funcionario["inicio_contrato"]).isoformat(), para_data(funcionario["fim_contrato"]).isoformat()
    c = db.consultar_um("SELECT * FROM contratos WHERE funcionario_id = ? ORDER BY numero DESC LIMIT 1",
                        (funcionario["id"],))
    if not c:
        cid = db.inserir("INSERT INTO contratos (funcionario_id, numero, inicio, fim) VALUES (?, ?, ?, ?)",
                         (funcionario["id"], 1, ini, fim))
        return {"id": cid, "funcionario_id": funcionario["id"], "numero": 1, "inicio": ini, "fim": fim}
    if (para_data(c["inicio"]).isoformat(), para_data(c["fim"]).isoformat()) != (ini, fim):
        db.executar("UPDATE contratos SET inicio = ?, fim = ? WHERE id = ?", (ini, fim, c["id"]))
        c = {**c, "inicio": ini, "fim": fim}
    return c


def tem_15_dias(funcionario_id: int) -> bool:
    """True se as férias do contrato atual estão divididas em dois períodos."""
    return db.consultar_um(
        "SELECT fe.id FROM ferias fe WHERE fe.funcionario_id = ? AND fe.periodo = 2 AND fe.contrato_id = "
        "(SELECT id FROM contratos WHERE funcionario_id = ? ORDER BY numero DESC LIMIT 1)",
        (funcionario_id, funcionario_id)) is not None


def periodos_padrao(fim_contrato: date, dividir: bool):
    """Devolve [(periodo, inicio, fim), ...]: os últimos 30 dias do contrato (ou 15 + 15)."""
    inicio = fim_contrato - timedelta(days=29)
    if not dividir:
        return [(1, inicio, fim_contrato)]
    inicio_2 = fim_contrato - timedelta(days=14)  # últimos 15 dias, contando o último
    return [(1, inicio, inicio_2 - timedelta(days=1)), (2, inicio_2, fim_contrato)]


def dias(inicio, fim) -> int:
    return (para_data(fim) - para_data(inicio)).days


def _criar_periodos(funcionario_id: int, contrato_id: int, fim_contrato: date, dividir: bool, status: str):
    for periodo, ini, fim in periodos_padrao(fim_contrato, dividir):
        db.inserir(
            "INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status) VALUES (?, ?, ?, ?, ?, ?)",
            (funcionario_id, contrato_id, periodo, ini.isoformat(), fim.isoformat(), status))


def sincronizar_ferias():
    """Equivale à 'atualização diária' do Apps Script; roda sempre que as telas abrem."""
    funcionarios = db.consultar(
        "SELECT id, inicio_contrato, inicio_aquisitivo, fim_contrato FROM funcionarios WHERE ativo = ?", (True,))
    for f in funcionarios:
        contrato = contrato_atual(f)
        status_auto = status_automatico(f)
        existentes = db.consultar("SELECT id, status FROM ferias WHERE contrato_id = ?", (contrato["id"],))
        if not existentes:
            _criar_periodos(f["id"], contrato["id"], para_data(f["fim_contrato"]), False, status_auto)
            continue
        for fe in existentes:
            if fe["status"] in STATUS_AUTOMATICOS and fe["status"] != status_auto:
                db.executar("UPDATE ferias SET status = ? WHERE id = ?", (status_auto, fe["id"]))


def recalcular_periodos(funcionario_id: int, dividir: bool):
    """Recria as datas das férias do contrato atual (ao mudar o fim do contrato ou marcar os 15 dias)."""
    f = db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (funcionario_id,))
    if not f:
        return
    contrato = contrato_atual(f)
    status_auto = status_automatico(f)
    atuais = {r["periodo"]: r for r in db.consultar("SELECT * FROM ferias WHERE contrato_id = ?", (contrato["id"],))}
    novos = periodos_padrao(para_data(f["fim_contrato"]), dividir)
    for periodo, ini, fim in novos:
        if periodo in atuais:
            if atuais[periodo].get("datas_manuais"):
                continue  # datas editadas à mão são preservadas
            db.executar("UPDATE ferias SET inicio = ?, fim = ? WHERE id = ?",
                        (ini.isoformat(), fim.isoformat(), atuais[periodo]["id"]))
        else:
            status = atuais.get(1, {}).get("status", status_auto)
            db.inserir(
                "INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (funcionario_id, contrato["id"], periodo, ini.isoformat(), fim.isoformat(), status))
    if not dividir:
        db.executar("DELETE FROM ferias WHERE contrato_id = ? AND periodo = 2", (contrato["id"],))


def saldos_de_ferias(funcionario_id: int | None = None, referencia: date | None = None) -> dict:
    """{funcionario_id: saldo} (regras_ferias.saldo) de todos os funcionários, ou só de um."""
    import regras_ferias as rf  # aqui dentro: regras_ferias importa regras

    filtro, params = (" WHERE funcionario_id = ?", (funcionario_id,)) if funcionario_id else ("", ())
    contratos = db.consultar("SELECT * FROM contratos" + filtro, params)
    ferias = db.consultar("SELECT funcionario_id, contrato_id, inicio, fim, status FROM ferias" + filtro, params)
    ref = referencia or hoje()
    # Agrupa uma vez por funcionário (em vez de varrer as listas inteiras para cada um).
    contratos_de, ferias_de = {}, {}
    for c in contratos:
        contratos_de.setdefault(c["funcionario_id"], []).append(c)
    for fe in ferias:
        ferias_de.setdefault(fe["funcionario_id"], []).append(fe)
    return {fid: rf.saldo(lista, ferias_de.get(fid, []), ref) for fid, lista in contratos_de.items()}


def sugestao_de_renovacao(funcionario) -> date:
    """Nova data de fim sugerida: a mesma duração do contrato atual, contada a partir do fim dele."""
    inicio, fim = para_data(funcionario["inicio_contrato"]), para_data(funcionario["fim_contrato"])
    meses = max(1, round(dias(inicio, fim) / 30.44))
    return somar_meses(fim, meses)


def renovar_contrato(funcionario_id: int, novo_fim: date) -> bool:
    """Renova o contrato até novo_fim. Devolve True se havia férias não tiradas (o saldo passa adiante).

    Rodar dentro de db.transacao() (quem chama grava o histórico na mesma transação).
    """
    f = db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (funcionario_id,))
    antigo = contrato_atual(f)
    novo_inicio = para_data(f["fim_contrato"]) + timedelta(days=1)
    periodos = db.consultar("SELECT * FROM ferias WHERE contrato_id = ?", (antigo["id"],))
    transferir = any(p["status"] != "Tirada" for p in periodos)
    dividir = transferir and any(p["periodo"] == 2 for p in periodos)
    # Férias tiradas ficam no contrato antigo (contam no saldo). As não tiradas ("Prevista" também:
    # as datas eram do contrato antigo) dão lugar aos períodos do contrato novo; os dias continuam no saldo.
    db.executar("DELETE FROM ferias WHERE contrato_id = ? AND status <> ?", (antigo["id"], "Tirada"))
    # Com férias por tirar, os 6 meses continuam contando de antes; senão, ciclo novo.
    inicio_aquisitivo = inicio_das_ferias(f).isoformat() if transferir else None
    db.executar("UPDATE funcionarios SET inicio_contrato = ?, fim_contrato = ?, inicio_aquisitivo = ? WHERE id = ?",
                (novo_inicio.isoformat(), novo_fim.isoformat(), inicio_aquisitivo, funcionario_id))
    cid = db.inserir("INSERT INTO contratos (funcionario_id, numero, inicio, fim) VALUES (?, ?, ?, ?)",
                     (funcionario_id, antigo["numero"] + 1, novo_inicio.isoformat(), novo_fim.isoformat()))
    f = {**f, "inicio_contrato": novo_inicio, "fim_contrato": novo_fim, "inicio_aquisitivo": inicio_aquisitivo}
    _criar_periodos(funcionario_id, cid, novo_fim, dividir, status_automatico(f))
    return transferir
