"""Backup do banco SQLite, com data no nome, guardando os últimos 14.

Uso (no Bash console ou como tarefa agendada do PythonAnywhere):
    /home/SEU_USUARIO/.virtualenvs/ephen/bin/python /home/SEU_USUARIO/ephen/backup.py

A cópia usa a API de backup do SQLite (consistente mesmo com o app no ar), não uma
cópia simples do arquivo. Pasta de destino: BACKUP_DIR no .env (padrão: backups/ ao lado
do projeto). Os backups contêm dados pessoais: não os coloque em pasta pública nem no Git.
"""
import glob
import os
import sys
from dotenv import load_dotenv

PASTA_DO_PROJETO = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(PASTA_DO_PROJETO, ".env"))

import db  # noqa: E402  (depois do .env, que define SQLITE_PATH)
import regras  # noqa: E402

MANTER = 14


def fazer_backup(pasta: str | None = None, manter: int = MANTER) -> str:
    if db.USA_POSTGRES:
        raise SystemExit("Este script é para SQLite. No PostgreSQL use o backup do provedor.")
    if not os.path.exists(db.SQLITE_PATH):
        raise SystemExit(f"Banco não encontrado: {db.SQLITE_PATH}")
    pasta = pasta or os.environ.get("BACKUP_DIR", "").strip() or os.path.join(PASTA_DO_PROJETO, "backups")
    os.makedirs(pasta, mode=0o700, exist_ok=True)
    carimbo = regras.agora().strftime("%Y-%m-%d_%H-%M-%S")
    destino = os.path.join(pasta, f"dados_{carimbo}.db")
    db.backup_para_arquivo(destino)
    os.chmod(destino, 0o600)  # só o dono do arquivo lê
    antigos = sorted(glob.glob(os.path.join(pasta, "dados_*.db")))[:-manter]
    for arquivo in antigos:
        os.remove(arquivo)
    return destino


if __name__ == "__main__":
    caminho = fazer_backup(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"Backup criado: {caminho}")
