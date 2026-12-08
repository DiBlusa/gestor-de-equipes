"""Gera dados FICTÍCIOS para ver o Ephen funcionando: python seed_demo.py

Cria, num banco vazio:
- 2 contas de demonstração (admin e visualizador), com as senhas do README;
- 25 funcionários com nomes inventados (estagiários, PSS e contratados), contratos (alguns renovados),
  férias em vários status e horários que seguem as regras (estagiário: 20h por semana; PSS e contratado:
  08:00-17:00), com o almoço distribuído pela sugestão de escala do próprio app;
- pedidos de ajuste de horário (aprovado, pendentes e recusado), feitos pelas próprias rotas do app,
  então passam pelas mesmas validações de quem usa a tela.

Não apaga nada: se o banco já tiver funcionários, o script para. Para recomeçar, apague o arquivo do banco
(dados.db, ou o que estiver em SQLITE_PATH) e rode de novo. Todos os nomes são inventados.
"""
import os
import re
import secrets
import sys
from datetime import timedelta

# Este script usa o app pelo cliente de teste do Flask: precisa de uma chave e de cookie sem HTTPS.
if not os.environ.get("SECRET_KEY"):
    os.environ["SECRET_KEY"] = secrets.token_hex(32)
os.environ["SESSION_COOKIE_SECURE"] = "false"

import app as aplicacao  # noqa: E402  (cria as tabelas)
import db  # noqa: E402
import regras  # noqa: E402
import regras_ajuste as ra  # noqa: E402
import regras_horario as rh  # noqa: E402
import senhas  # noqa: E402
import seguranca  # noqa: E402

CONTAS = [  # nome, login, e-mail, senha (só para a demonstração local), admin
    ("Admin Demo", "admin.demo", "admin.demo@exemplo.com", "Demo#Ephen2026", True),
    ("Visualizador Demo", "visualizador.demo", "visualizador.demo@exemplo.com", "Visor#Ephen2026", False),
]

M1, M2, M3, M4 = ("08:00", "12:00"), ("09:00", "13:00"), ("12:00", "16:00"), ("13:00", "17:00")
D1, D2 = ("08:00", "16:00"), ("09:00", "17:00")
SEG, TER, QUA, QUI, SEX = range(5)
ESCALAS = {  # estagiário: só os horários permitidos, 20h por semana
    "A": {d: M1 for d in range(5)}, "B": {d: M4 for d in range(5)}, "C": {d: M2 for d in range(5)},
    "D": {d: M3 for d in range(5)}, "E": {SEG: D1, QUA: D1, SEX: M1}, "F": {SEG: M4, TER: D2, QUI: D2},
    "G": {SEG: D2, TER: M4, QUA: M4, QUI: M4}, "H": {SEG: M3, TER: M3, QUA: M3, QUI: M3, SEX: M1},
    "I": {SEG: M1, TER: M1, QUA: D1, SEX: M1}, "J": {TER: D2, QUI: D2, SEX: M2},
}
INTEGRAL = {d: ("08:00", "17:00") for d in range(5)}

# nome, cargo, setor, escala (estagiário), começou há N meses, duração do contrato (meses), renovações, férias
FUNCIONARIOS = [
    ("Helena Duarte Campos", "PSS", "Atendimento", None, 8, 12, 0, "Prevista"),
    ("Rafael Moura Antunes", "Contratado", "Atendimento", None, 26, 12, 2, None),
    ("Bianca Freitas Lopes", "Contratado", "Atendimento", None, 11, 12, 0, None),
    ("Otávio Lins Barreto", "PSS", "Atendimento", None, 3, 12, 0, None),
    ("Alice Ramos Teixeira", "Estagiário", "Atendimento", "A", 7, 12, 0, None),
    ("Bruno Siqueira Pires", "Estagiário", "Atendimento", "B", 5, 12, 0, None),
    ("Clara Nogueira Dias", "Estagiário", "Atendimento", "E", 9, 12, 0, "Prevista"),
    ("Davi Rezende Castro", "Estagiário", "Atendimento", "D", 14, 12, 1, None),
    ("Elisa Prado Monteiro", "Estagiário", "Atendimento", "G", 2, 12, 0, None),
    ("Felipe Arruda Coelho", "Estagiário", "Atendimento", "C", 6, 12, 0, None),
    ("Gabriel Tavares Melo", "Contratado", "Financeiro", None, 10, 24, 0, "Prevista"),
    ("Heitor Brandão Leal", "PSS", "Financeiro", None, 18, 12, 1, None),
    ("Ísis Carvalho Paiva", "Contratado", "Financeiro", None, 4, 12, 0, None),
    ("João Vitor Amaral", "Estagiário", "Financeiro", "F", 8, 12, 0, None),
    ("Laura Mendes Fontes", "Estagiário", "Financeiro", "H", 11, 12, 0, "Tirada"),
    ("Marina Queiroz Sales", "Estagiário", "Financeiro", "J", 1, 12, 0, None),
    ("Nicolas Farias Rocha", "Estagiário", "Financeiro", "A", 7, 12, 0, None),
    ("Olívia Bastos Guerra", "Contratado", "Administrativo", None, 30, 24, 1, None),
    ("Paulo Henrique Viana", "PSS", "Administrativo", None, 9, 12, 0, "Tirada"),
    ("Quésia Lima Fortes", "Contratado", "Administrativo", None, 6, 12, 0, None),
    ("Renan Assis Correia", "PSS", "Administrativo", None, 13, 12, 0, None),
    ("Sofia Castelo Branco", "Estagiário", "Administrativo", "I", 7, 12, 0, None),
    ("Tomás Valente Reis", "Estagiário", "Administrativo", "B", 4, 12, 0, None),
    ("Úrsula Diniz Prado", "Estagiário", "Administrativo", "C", 10, 12, 0, None),
    ("Vítor Hugo Saraiva", "Estagiário", "Administrativo", "D", 3, 12, 0, None),
]
INATIVOS = {"Renan Assis Correia"}  # contrato encerrado: aparece como inativo


def criar_contas():
    for nome, login, email, senha, admin in CONTAS:
        assert not senhas.problemas_na_senha(senha), senha
        db.inserir("INSERT INTO usuarios (nome, login, email, cargo, senha_hash, aprovado, admin, precisa_trocar_senha) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (nome, login, email, "Demonstração", senhas.gerar_hash(senha), True, admin, False))


def criar_funcionarios(hoje):
    ids = {}
    for nome, cargo, setor, escala, meses, duracao, renovacoes, _ in FUNCIONARIOS:
        inicio = regras.somar_meses(hoje.replace(day=1), -meses)
        fim = regras.somar_meses(inicio, duracao) - timedelta(days=1)
        fid = db.inserir("INSERT INTO funcionarios (nome, cargo, setor, inicio_contrato, fim_contrato, ativo) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (nome, cargo, setor, inicio.isoformat(), fim.isoformat(), True))
        ids[nome] = fid
        for d, (ent, sai) in (ESCALAS[escala] if escala else INTEGRAL).items():
            db.inserir("INSERT INTO horarios (funcionario_id, dia_semana, entrada, saida) VALUES (?, ?, ?, ?)",
                       (fid, d, ent, sai))
        regras.sincronizar_ferias()
        for _ in range(renovacoes):  # renova como a tela faz: as férias do contrato antigo ficam tiradas
            db.executar("UPDATE ferias SET status = 'Tirada' WHERE funcionario_id = ?", (fid,))
            f = db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (fid,))
            fim_antigo = regras.para_data(f["fim_contrato"])
            novo_fim = regras.somar_meses(fim_antigo + timedelta(days=1), duracao) - timedelta(days=1)
            transferidas = regras.renovar_contrato(fid, novo_fim)
            db.inserir("INSERT INTO renovacoes (funcionario_id, inicio_anterior, fim_anterior, inicio_novo, fim_novo, "
                       "ferias_transferidas, autor, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (fid, str(f["inicio_contrato"])[:10], fim_antigo.isoformat(),
                        (fim_antigo + timedelta(days=1)).isoformat(), novo_fim.isoformat(), transferidas, "Admin Demo",
                        seguranca.para_texto(seguranca.agora_utc())))
    return ids


def marcar_ferias(ids):
    for nome, *_resto, ferias in FUNCIONARIOS:
        if ferias:  # só o período do contrato atual
            db.executar("UPDATE ferias SET status = ? WHERE contrato_id = "
                        "(SELECT id FROM contratos WHERE funcionario_id = ? ORDER BY numero DESC LIMIT 1)",
                        (ferias, ids[nome]))


def distribuir_almocos():
    """O almoço de cada dia vem da sugestão de escala do app (respeita o mínimo de cada setor)."""
    ativos = db.consultar("SELECT * FROM funcionarios WHERE ativo = ?", (True,))
    for dia, nome_dia in enumerate(regras.DIAS_SEMANA):
        pessoas = []
        for f in ativos:
            h = db.consultar_um("SELECT * FROM horarios WHERE funcionario_id = ? AND dia_semana = ?", (f["id"], dia))
            if h:
                pessoas.append({**h, "id": f["id"], "horario_id": h["id"], "nome": f["nome"], "cargo": f["cargo"],
                                "setor": f["setor"]})
        sugestao, _ = rh.sugerir_almocos(pessoas, nome_dia)
        for p in pessoas:
            if p["id"] in sugestao:
                ai, af = sugestao[p["id"]]
                db.executar("UPDATE horarios SET almoco_inicio = ?, almoco_fim = ? WHERE id = ?", (ai, af, p["horario_id"]))
    # Inativos ficam fora da escala do dia: almoço fixo ao meio-dia, se o horário exigir.
    for f in db.consultar("SELECT * FROM funcionarios WHERE ativo = ?", (False,)):
        for h in db.consultar("SELECT * FROM horarios WHERE funcionario_id = ?", (f["id"],)):
            exigido = rh.almoco_exigido(rh.vinculo(f["cargo"]), h["entrada"], h["saida"])
            if exigido:
                db.executar("UPDATE horarios SET almoco_inicio = ?, almoco_fim = ? WHERE id = ?",
                            ("12:00", rh.hhmm(rh.minutos("12:00") + exigido), h["id"]))


def criar_pedidos(ids, hoje):
    """Pedidos de ajuste pelas rotas do app (mesmas validações da tela)."""
    cliente = aplicacao.app.test_client()
    token = lambda url: re.search(r'name="csrf" value="([^"]+)', cliente.get(url).get_data(as_text=True)).group(1)  # noqa: E731
    cliente.post("/login", data={"csrf": token("/login"), "usuario": "admin.demo", "senha": CONTAS[0][3]})
    csrf = token("/consulta")
    esta = ra.segunda_da_semana(hoje)
    proxima = esta + timedelta(days=7)
    d = lambda seg, i: (seg + timedelta(days=i)).isoformat()  # noqa: E731

    def pedir(corpo):
        r = cliente.post("/ajustes", json=corpo, headers={"X-CSRFToken": csrf})
        dados = r.get_json()
        if not dados or not dados.get("ok"):
            sys.exit(f"Pedido de demonstração recusado pelo app: {dados}")
        return dados["id"]

    def decidir(aid, acao, **extra):
        cliente.post(f"/ajustes/{aid}/{acao}", data={"csrf": csrf, **extra})

    # 1. Aprovado, nesta semana: Alice folga na quarta e faz 8h na quinta.
    alice = ids["Alice Ramos Teixeira"]
    decidir(pedir({"tipo": "TROCAR_HORARIO", "semana": d(esta, 0), "motivo": "Prova na faculdade", "dias": [
        {"funcionario_id": alice, "data": d(esta, QUA), "turnos": []},
        {"funcionario_id": alice, "data": d(esta, QUI), "turnos": [{"inicio": "08:00", "fim": "16:00"}]}]}), "aprovar")
    # 2. Pendente, troca no mesmo dia: Nicolas fica com a tarde do Bruno na quarta, e o Bruno com a manhã dele.
    pedir({"tipo": "TROCA_COLEGA", "motivo": "Consulta médica de manhã", "troca": {
        "funcionario_id": ids["Nicolas Farias Rocha"], "colega_id": ids["Bruno Siqueira Pires"],
        "de": {"data": d(proxima, QUA), "inicio": "08:00", "fim": "12:00"}, "para": {"inicio": "13:00", "fim": "17:00"}}})
    # 3. Pendente, troca em dois dias: Felipe cobre a terça à tarde do Tomás; o Tomás faz a quinta de manhã do Felipe.
    pedir({"tipo": "TROCA_COLEGA", "motivo": "Trabalho em grupo da faculdade", "troca": {
        "funcionario_id": ids["Tomás Valente Reis"], "colega_id": ids["Felipe Arruda Coelho"],
        "de": {"data": d(proxima, TER), "inicio": "13:00", "fim": "17:00"},
        "compensa": {"data": d(proxima, QUI), "inicio": "09:00", "fim": "13:00"}}})
    # 4. Recusado, com motivo: Davi queria folgar na segunda e fazer 8h na terça.
    davi = ids["Davi Rezende Castro"]
    decidir(pedir({"tipo": "TROCAR_HORARIO", "semana": d(proxima, 0), "motivo": "Viagem em família", "dias": [
        {"funcionario_id": davi, "data": d(proxima, SEG), "turnos": []},
        {"funcionario_id": davi, "data": d(proxima, TER), "turnos": [{"inicio": "08:00", "fim": "16:00"}]}]}),
        "recusar", motivo_recusa="O atendimento fica com pouca gente na segunda.")


def main():
    if db.consultar_um("SELECT COUNT(*) AS n FROM funcionarios")["n"]:
        sys.exit("O banco já tem funcionários. Para gerar a demonstração, apague o arquivo do banco "
                 f"({db.SQLITE_PATH}) e rode de novo.")
    hoje = regras.hoje()
    with db.transacao():
        criar_contas()
        ids = criar_funcionarios(hoje)
        marcar_ferias(ids)
        db.executar("UPDATE funcionarios SET ativo = ? WHERE nome IN (%s)" % ",".join("?" * len(INATIVOS)),
                    (False, *INATIVOS))
        distribuir_almocos()
    criar_pedidos(ids, hoje)
    print(f"Pronto: {len(FUNCIONARIOS)} funcionários fictícios em {db.SQLITE_PATH}.")
    for nome, login, _, senha, admin in CONTAS:
        print(f"  {'Admin' if admin else 'Visualizador'}: {login} / {senha}")


if __name__ == "__main__":
    main()
