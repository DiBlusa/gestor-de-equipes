"""Saldo de férias por funcionário, acumulado entre renovações (funções puras: sem banco).

- A cada MESES_POR_AQUISICAO meses completos de um contrato, contados do início DAQUELE contrato,
  o funcionário ganha DIAS_POR_AQUISICAO dias. Período incompleto não gera dias.
  O marco que cai no dia seguinte ao fim do contrato conta (contrato de 01/01 a 31/12 completa
  12 meses em 01/01 do ano seguinte).
- Saldo = dias ganhos em todos os contratos - dias com status em STATUS_TIRADA.
  O saldo não zera na renovação: o que sobra de um contrato passa para o seguinte.
- Férias com status em STATUS_AGENDADA ainda não saem do saldo; aparecem como "agendado".
- Os dias de um período contam o primeiro e o último dia (01/07 a 15/07 = 15 dias).
"""
from datetime import date, timedelta

from regras import para_data, somar_meses

MESES_POR_AQUISICAO = 6
DIAS_POR_AQUISICAO = 15
STATUS_TIRADA = {"Tirada"}
STATUS_AGENDADA = {"Prevista"}


def dias_ferias(inicio, fim) -> int:
    """Dias de um período de férias, contando o primeiro e o último dia."""
    return (para_data(fim) - para_data(inicio)).days + 1


def _marcos(inicio: date, fim: date):
    """Datas em que o contrato completa cada bloco de meses (até o dia seguinte ao fim)."""
    k = 1
    while (marco := somar_meses(inicio, MESES_POR_AQUISICAO * k)) <= fim + timedelta(days=1):
        yield marco
        k += 1


def dias_ganhos(inicio, fim, hoje: date) -> int:
    return DIAS_POR_AQUISICAO * sum(1 for m in _marcos(para_data(inicio), para_data(fim)) if m <= hoje)


def proxima_aquisicao(inicio, fim, hoje: date) -> date | None:
    """Próximo marco do contrato depois de hoje (None se o contrato acaba antes de completar outro)."""
    return next((m for m in _marcos(para_data(inicio), para_data(fim)) if m > hoje), None)


def nome_contrato(numero: int) -> str:
    return "Contrato 1" if numero == 1 else f"Renovação {numero - 1}"


def saldo(contratos, ferias, hoje: date) -> dict:
    """contratos: [{id, numero, inicio, fim}]; ferias: [{contrato_id, inicio, fim, status}].

    Devolve restantes, agendado, disponivel, proxima (data ou None) e o detalhe por contrato
    (ganhos, tirados e o saldo que passou para o seguinte)."""
    contratos = sorted(contratos, key=lambda c: c["numero"])
    detalhe, acumulado, agendado = [], 0, 0
    for c in contratos:
        do_contrato = [fe for fe in ferias if fe["contrato_id"] == c["id"]]
        ganhos = dias_ganhos(c["inicio"], c["fim"], hoje)
        tirados = sum(dias_ferias(fe["inicio"], fe["fim"]) for fe in do_contrato if fe["status"] in STATUS_TIRADA)
        agendado += sum(dias_ferias(fe["inicio"], fe["fim"]) for fe in do_contrato
                        if fe["status"] in STATUS_AGENDADA)
        acumulado += ganhos - tirados
        detalhe.append({"numero": c["numero"], "nome": nome_contrato(c["numero"]),
                        "inicio": para_data(c["inicio"]), "fim": para_data(c["fim"]),
                        "ganhos": ganhos, "tirados": tirados, "saldo_final": acumulado})
    atual = contratos[-1] if contratos else None
    return {"restantes": acumulado, "agendado": agendado, "disponivel": acumulado - agendado,
            "proxima": proxima_aquisicao(atual["inicio"], atual["fim"], hoje) if atual else None,
            "contratos": detalhe}
