"""Camada de banco de dados.

- Sem DATABASE_URL  -> usa SQLite (arquivo dados.db na pasta do projeto, ou SQLITE_PATH).
                       Usado no PC e no PythonAnywhere.
- Com DATABASE_URL  -> usa PostgreSQL (Neon, Supabase, Cloud SQL...), usado no Cloud Run.

As consultas são escritas com "?" e convertidas para "%s" quando o banco é PostgreSQL.
Toda consulta recebe os valores como PARÂMETROS (nunca montando SQL com texto do usuário).

Transações: por padrão cada comando é gravado sozinho. Para gravar várias coisas
"tudo ou nada", use:

    with db.transacao():
        db.executar(...)
        db.inserir(...)

Dentro do bloco, todos os comandos usam a mesma conexão; se der erro no meio, nada é gravado.
"""
import contextvars
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import timedelta

import logins

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USA_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

# Caminho absoluto: no PythonAnywhere o diretório atual do WSGI NÃO é a pasta do projeto.
PASTA_DO_PROJETO = os.path.dirname(os.path.abspath(__file__))
_caminho = os.environ.get("SQLITE_PATH", "").strip() or "dados.db"
SQLITE_PATH = _caminho if os.path.isabs(_caminho) else os.path.join(PASTA_DO_PROJETO, _caminho)
# Tempo (s) que uma conexão espera outra terminar de gravar antes de dar "database is locked".
SQLITE_TIMEOUT = 15

if USA_POSTGRES:
    import psycopg
    from psycopg.rows import dict_row

# Conexão da transação em andamento (se houver), separada por requisição/thread.
_conexao_da_transacao = contextvars.ContextVar("conexao_da_transacao", default=None)


def _sql(query: str) -> str:
    return query.replace("?", "%s") if USA_POSTGRES else query


def _abrir():
    if USA_POSTGRES:
        return psycopg.connect(DATABASE_URL, row_factory=dict_row)
    conn = sqlite3.connect(SQLITE_PATH, timeout=SQLITE_TIMEOUT)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {int(SQLITE_TIMEOUT * 1000)}")
    return conn


@contextmanager
def conectar():
    em_andamento = _conexao_da_transacao.get()
    if em_andamento is not None:  # dentro de db.transacao(): quem abriu é quem grava
        yield em_andamento
        return
    conn = _abrir()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def transacao():
    """Agrupa vários comandos: ou grava todos, ou nenhum."""
    if _conexao_da_transacao.get() is not None:  # transação dentro de transação: usa a de fora
        yield
        return
    conn = _abrir()
    marca = _conexao_da_transacao.set(conn)
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _conexao_da_transacao.reset(marca)
        conn.close()


def consultar(query, params=()):
    with conectar() as conn:
        cur = conn.execute(_sql(query), params)
        return [dict(linha) for linha in cur.fetchall()]


def consultar_um(query, params=()):
    linhas = consultar(query, params)
    return linhas[0] if linhas else None


def executar(query, params=()):
    with conectar() as conn:
        conn.execute(_sql(query), params)


def inserir(query, params=()):
    """Executa um INSERT e devolve o id criado."""
    with conectar() as conn:
        if USA_POSTGRES:
            cur = conn.execute(_sql(query) + " RETURNING id", params)
            return cur.fetchone()["id"]
        cur = conn.execute(query, params)
        return cur.lastrowid


def criar_tabelas():
    pk = "SERIAL PRIMARY KEY" if USA_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # Datas/horas das tabelas de segurança: texto ISO em UTC ("2026-11-29 18:00:00"),
    # igual nos dois bancos; a tela converte para o horário de Brasília.
    comandos = [
        f"""CREATE TABLE IF NOT EXISTS funcionarios (
            id {pk},
            nome TEXT NOT NULL,
            cargo TEXT,
            setor TEXT,
            inicio_contrato DATE NOT NULL,
            fim_contrato DATE NOT NULL,
            inicio_aquisitivo DATE,
            ativo BOOLEAN NOT NULL DEFAULT TRUE,
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        # Todos os contratos de cada funcionário (nº 1 = o primeiro; cada renovação cria o seguinte).
        # O contrato atual é o de maior número e tem as mesmas datas de funcionarios.inicio/fim_contrato.
        f"""CREATE TABLE IF NOT EXISTS contratos (
            id {pk},
            funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
            numero INTEGER NOT NULL,
            inicio DATE NOT NULL,
            fim DATE NOT NULL,
            UNIQUE (funcionario_id, numero)
        )""",
        _sql_ferias("ferias", pk),
        # Histórico das renovações de contrato (o período antigo e o novo, quem renovou e quando).
        f"""CREATE TABLE IF NOT EXISTS renovacoes (
            id {pk},
            funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
            inicio_anterior DATE NOT NULL,
            fim_anterior DATE NOT NULL,
            inicio_novo DATE NOT NULL,
            fim_novo DATE NOT NULL,
            ferias_transferidas BOOLEAN NOT NULL,
            autor TEXT,
            criado_em TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_renovacoes_funcionario ON renovacoes (funcionario_id)",
        # Ajustes de horário (pedidos de mudança pontual) e as exceções que cada um cria, por data.
        # Horário efetivo de um dia = exceções do ajuste APROVADO mais recente para aquele dia; senão, a
        # escala base (tabela horarios). Regras em regras_ajuste.py.
        f"""CREATE TABLE IF NOT EXISTS ajustes_horario (
            id {pk},
            tipo TEXT NOT NULL,
            motivo TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDENTE',
            criado_por TEXT NOT NULL,
            criado_por_nome TEXT,
            criado_em TEXT NOT NULL,
            decidido_por TEXT,
            decidido_por_nome TEXT,
            decidido_em TEXT,
            motivo_recusa TEXT,
            resumo TEXT
        )""",
        f"""CREATE TABLE IF NOT EXISTS horario_excecoes (
            id {pk},
            ajuste_id INTEGER NOT NULL REFERENCES ajustes_horario(id) ON DELETE CASCADE,
            funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
            data DATE NOT NULL,
            inicio TEXT,
            fim TEXT,
            almoco_inicio TEXT,
            almoco_fim TEXT
        )""",
        "CREATE INDEX IF NOT EXISTS idx_excecoes_funcionario_data ON horario_excecoes (funcionario_id, data)",
        f"""CREATE TABLE IF NOT EXISTS horarios (
            id {pk},
            funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
            dia_semana INTEGER NOT NULL,
            entrada TEXT,
            saida TEXT,
            almoco_inicio TEXT,
            almoco_fim TEXT,
            UNIQUE (funcionario_id, dia_semana)
        )""",
        f"""CREATE TABLE IF NOT EXISTS usuarios (
            id {pk},
            nome TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            login TEXT,
            cargo TEXT,
            senha_hash TEXT,
            google_id TEXT UNIQUE,
            aprovado BOOLEAN NOT NULL DEFAULT FALSE,
            admin BOOLEAN NOT NULL DEFAULT FALSE,
            precisa_trocar_senha BOOLEAN NOT NULL DEFAULT FALSE,
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        # Sessões guardadas no servidor: o cookie leva só um token aleatório; aqui fica o
        # HASH dele (vazar o banco não entrega sessões válidas). Apagar a linha = derrubar a sessão.
        f"""CREATE TABLE IF NOT EXISTS sessoes (
            id {pk},
            token_hash TEXT NOT NULL UNIQUE,
            usuario_id INTEGER REFERENCES usuarios(id) ON DELETE CASCADE,
            principal BOOLEAN NOT NULL DEFAULT FALSE,
            criada_em TEXT NOT NULL,
            ultimo_acesso TEXT NOT NULL
        )""",
        # Tentativas de login / "esqueci a senha" / senha atual errada (limites por conta e por IP).
        f"""CREATE TABLE IF NOT EXISTS tentativas (
            id {pk},
            tipo TEXT NOT NULL,
            conta TEXT,
            ip TEXT,
            sucesso BOOLEAN NOT NULL,
            criado_em TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_tentativas_conta ON tentativas (tipo, conta, criado_em)",
        "CREATE INDEX IF NOT EXISTS idx_tentativas_ip ON tentativas (tipo, ip, criado_em)",
        # Auditoria: quem fez o quê, quando e de onde. NUNCA guarda senha, token ou cookie.
        f"""CREATE TABLE IF NOT EXISTS auditoria (
            id {pk},
            criado_em TEXT NOT NULL,
            autor_id INTEGER,
            autor TEXT,
            acao TEXT NOT NULL,
            alvo TEXT,
            detalhe TEXT,
            ip TEXT
        )""",
        "CREATE INDEX IF NOT EXISTS idx_auditoria_data ON auditoria (criado_em)",
        f"""CREATE TABLE IF NOT EXISTS solicitacoes_senha (
            id {pk},
            usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
            criado_em TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pendente',
            atendida_em TEXT,
            atendida_por TEXT
        )""",
    ]
    if not USA_POSTGRES:
        ativar_wal()
    with conectar() as conn:
        for c in comandos:
            conn.execute(c)
        # Colunas adicionadas depois da primeira versão (bancos antigos não as têm).
        _garantir_coluna(conn, "ferias", "datas_manuais", "BOOLEAN NOT NULL DEFAULT FALSE")
        _garantir_coluna(conn, "usuarios", "precisa_trocar_senha", "BOOLEAN NOT NULL DEFAULT FALSE")
        _garantir_coluna(conn, "usuarios", "login", "TEXT")
        _garantir_coluna(conn, "funcionarios", "inicio_aquisitivo", "DATE")
        _garantir_coluna(conn, "horarios", "almoco_inicio", "TEXT")
        _garantir_coluna(conn, "horarios", "almoco_fim", "TEXT")
        _preencher_logins(conn)
        _garantir_coluna(conn, "ajustes_horario", "motivo_recusa", "TEXT")
        _garantir_coluna(conn, "ajustes_horario", "resumo", "TEXT")
        _garantir_coluna(conn, "horario_excecoes", "almoco_inicio", "TEXT")
        _garantir_coluna(conn, "horario_excecoes", "almoco_fim", "TEXT")
        coluna_estimado_nova = _garantir_coluna(conn, "ferias", "estimado", "BOOLEAN NOT NULL DEFAULT FALSE")
        _migrar_contratos(conn, pk)
        if coluna_estimado_nova:
            _marcar_estimados(conn)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_usuarios_login ON usuarios (login)")


# Só estes nomes podem ir para o ALTER TABLE abaixo (eles entram no SQL como texto).
_COLUNAS_MIGRAVEIS = {("ferias", "datas_manuais"), ("usuarios", "precisa_trocar_senha"), ("usuarios", "login"),
                      ("funcionarios", "inicio_aquisitivo"), ("horarios", "almoco_inicio"),
                      ("horarios", "almoco_fim"), ("ferias", "estimado"),
                      ("ajustes_horario", "motivo_recusa"), ("ajustes_horario", "resumo"),
                      ("horario_excecoes", "almoco_inicio"), ("horario_excecoes", "almoco_fim")}


def _preencher_logins(conn):
    """Contas criadas antes do login por nome: gera o login a partir do nome (ex.: cconceicao)."""
    ph = "%s" if USA_POSTGRES else "?"
    linhas = [dict(l) for l in conn.execute("SELECT id, nome, login FROM usuarios ORDER BY id").fetchall()]
    usados = {l["login"] for l in linhas if l["login"]}
    for l in linhas:
        if not l["login"]:
            novo = logins.login_livre(l["nome"], usados)
            usados.add(novo)
            conn.execute(f"UPDATE usuarios SET login = {ph} WHERE id = {ph}", (novo, l["id"]))


def _sql_ferias(nome, pk):
    """Tabela de férias: cada período pertence a um contrato (períodos 1 e 2 de cada contrato)."""
    return f"""CREATE TABLE IF NOT EXISTS {nome} (
            id {pk},
            funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
            contrato_id INTEGER REFERENCES contratos(id) ON DELETE CASCADE,
            periodo INTEGER NOT NULL DEFAULT 1,
            inicio DATE NOT NULL,
            fim DATE NOT NULL,
            status TEXT NOT NULL DEFAULT 'Aguardando',
            datas_manuais BOOLEAN NOT NULL DEFAULT FALSE,
            estimado BOOLEAN NOT NULL DEFAULT FALSE,
            UNIQUE (contrato_id, periodo)
        )"""


def _tem_coluna(conn, tabela, coluna):
    if USA_POSTGRES:
        return conn.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
            (tabela, coluna)).fetchone() is not None
    return any(linha[1] == coluna for linha in conn.execute(f"PRAGMA table_info({tabela})"))


def _migrar_contratos(conn, pk):
    """Bancos de antes do saldo de férias: cria o histórico de contratos sem perder dados.

    1. ferias ganha contrato_id e o UNIQUE passa a ser (contrato_id, periodo). No SQLite a tabela
       é recriada (o SQLite não troca constraint); no PostgreSQL, ALTER TABLE.
    2. Para cada funcionário sem contratos: cada linha de renovacoes vira um contrato antigo
       (inicio_anterior/fim_anterior) e o contrato atual vira o último. Cada férias vai para o
       contrato que contém a data de início dela (ou para o atual).
    3. Renovações feitas com as férias todas tiradas apagavam o registro: nesses contratos,
       considera tirados todos os dias ganhos (cria um período "Tirada" no fim do contrato).
    4. O período padrão antigo começava 1 mês antes do fim; passa a ter 30 dias (fim - 29).
    """
    import regras  # aqui dentro: regras importa db
    import regras_ferias as rf

    if not _tem_coluna(conn, "ferias", "contrato_id"):
        if USA_POSTGRES:
            conn.execute("ALTER TABLE ferias ADD COLUMN contrato_id INTEGER REFERENCES contratos(id) ON DELETE CASCADE")
            conn.execute("ALTER TABLE ferias DROP CONSTRAINT IF EXISTS ferias_funcionario_id_periodo_key")
            conn.execute("ALTER TABLE ferias ADD CONSTRAINT ferias_contrato_id_periodo_key UNIQUE (contrato_id, periodo)")
        else:
            conn.execute(_sql_ferias("ferias_nova", pk))
            conn.execute("INSERT INTO ferias_nova (id, funcionario_id, periodo, inicio, fim, status, datas_manuais) "
                         "SELECT id, funcionario_id, periodo, inicio, fim, status, datas_manuais FROM ferias")
            conn.execute("DROP TABLE ferias")
            conn.execute("ALTER TABLE ferias_nova RENAME TO ferias")

    ph = "%s" if USA_POSTGRES else "?"
    sem_contrato = [dict(l) for l in conn.execute(
        "SELECT * FROM funcionarios f WHERE NOT EXISTS (SELECT 1 FROM contratos c WHERE c.funcionario_id = f.id) "
        "ORDER BY id").fetchall()]
    for f in sem_contrato:
        renovacoes = [dict(l) for l in conn.execute(
            f"SELECT * FROM renovacoes WHERE funcionario_id = {ph} ORDER BY id", (f["id"],)).fetchall()]
        periodos = [(r["inicio_anterior"], r["fim_anterior"], bool(r["ferias_transferidas"])) for r in renovacoes]
        periodos.append((f["inicio_contrato"], f["fim_contrato"], True))
        contratos = []
        for numero, (ini, fim, transferidas) in enumerate(periodos, start=1):
            sql = (f"INSERT INTO contratos (funcionario_id, numero, inicio, fim) VALUES ({ph}, {ph}, {ph}, {ph})"
                   + (" RETURNING id" if USA_POSTGRES else ""))
            cur = conn.execute(sql, (f["id"], numero, regras.para_data(ini).isoformat(),
                                     regras.para_data(fim).isoformat()))
            cid = cur.fetchone()["id"] if USA_POSTGRES else cur.lastrowid
            contratos.append({"id": cid, "inicio": regras.para_data(ini), "fim": regras.para_data(fim),
                              "transferidas": transferidas, "ferias": 0})
        for fe in [dict(l) for l in conn.execute(
                f"SELECT * FROM ferias WHERE funcionario_id = {ph} AND contrato_id IS NULL", (f["id"],)).fetchall()]:
            ini = regras.para_data(fe["inicio"])
            c = next((c for c in contratos if c["inicio"] <= ini <= c["fim"]), contratos[-1])
            c["ferias"] += 1
            novo_inicio = ini
            if ini == regras.somar_meses(c["fim"], -1):  # padrão antigo -> padrão de 30 dias
                novo_inicio = c["fim"] - timedelta(days=29)
            conn.execute(f"UPDATE ferias SET contrato_id = {ph}, inicio = {ph} WHERE id = {ph}",
                         (c["id"], novo_inicio.isoformat(), fe["id"]))
        for c in contratos[:-1]:
            ganhos = rf.dias_ganhos(c["inicio"], c["fim"], c["fim"] + timedelta(days=1))
            if not c["transferidas"] and not c["ferias"] and ganhos:
                conn.execute(
                    "INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status, datas_manuais, "
                    f"estimado) VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                    (f["id"], c["id"], 1, (c["fim"] - timedelta(days=ganhos - 1)).isoformat(), c["fim"].isoformat(),
                     "Tirada", True, True))


def _marcar_estimados(conn):
    """Bancos migrados antes da coluna "estimado": marca os períodos que a migração dos contratos criou.

    São os "Tirada" com datas manuais, 1º período, terminando no fim de um contrato antigo cuja
    renovação foi feita com as férias já tiradas (o registro original tinha sido apagado)."""
    import regras  # aqui dentro: regras importa db

    ph = "%s" if USA_POSTGRES else "?"
    linhas = [dict(l) for l in conn.execute(
        "SELECT fe.id, fe.fim, c.fim AS fim_contrato, c.inicio AS inicio_contrato, c.funcionario_id "
        "FROM ferias fe JOIN contratos c ON c.id = fe.contrato_id "
        f"WHERE fe.status = {ph} AND fe.datas_manuais = {ph} AND fe.periodo = 1", ("Tirada", True)).fetchall()]
    for l in linhas:
        if regras.para_data(l["fim"]) != regras.para_data(l["fim_contrato"]):
            continue
        renovada_sem_ferias = conn.execute(
            f"SELECT 1 FROM renovacoes WHERE funcionario_id = {ph} AND inicio_anterior = {ph} "
            f"AND ferias_transferidas = {ph}",
            (l["funcionario_id"], regras.para_data(l["inicio_contrato"]).isoformat(), False)).fetchone()
        if renovada_sem_ferias:
            conn.execute(f"UPDATE ferias SET estimado = {ph} WHERE id = {ph}", (True, l["id"]))


def _garantir_coluna(conn, tabela, coluna, definicao):
    """Cria a coluna se não existir. Devolve True quando criou (banco antigo)."""
    if (tabela, coluna) not in _COLUNAS_MIGRAVEIS:
        raise ValueError(f"Migração não prevista: {tabela}.{coluna}")
    if _tem_coluna(conn, tabela, coluna):
        return False
    conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")
    return True


def ativar_wal():
    """WAL deixa leituras e uma gravação acontecerem ao mesmo tempo (vários acessos sem travar).

    O modo fica gravado no próprio arquivo, então basta ativar uma vez ao subir o app.
    """
    with sqlite3.connect(SQLITE_PATH, timeout=SQLITE_TIMEOUT) as conn:
        modo = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if modo.lower() == "wal":
            conn.execute("PRAGMA synchronous = NORMAL")
    conn.close()


def backup_para_arquivo(destino: str):
    """Cópia consistente do SQLite usando a API de backup (inclui o que está no -wal)."""
    origem = sqlite3.connect(SQLITE_PATH, timeout=SQLITE_TIMEOUT)
    copia = sqlite3.connect(destino)
    try:
        origem.backup(copia)
        copia.execute("PRAGMA journal_mode = DELETE")  # arquivo único, abre em qualquer lugar
    finally:
        copia.close()
        origem.close()


def backup_sqlite() -> bytes:
    """Mesma cópia, devolvida em memória (botão "Baixar backup")."""
    with tempfile.TemporaryDirectory() as pasta:
        destino = os.path.join(pasta, "backup.db")
        backup_para_arquivo(destino)
        with open(destino, "rb") as f:
            return f.read()
