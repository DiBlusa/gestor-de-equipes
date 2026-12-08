# Segurança e operação

Como o sistema protege os dados, como testar, criar o primeiro admin, fazer backup e
restaurar. Para publicar, veja o [guia de publicação](PUBLICACAO.md).

## Proteções em vigor

| Área | O que o sistema faz |
|---|---|
| **Contas** | Só administradores criam contas, com uma **senha temporária** (mostrada uma única vez) que a pessoa troca no primeiro acesso. Não existe cadastro público. Login com Google só para e-mails já cadastrados. |
| **Senhas** | Hash **argon2id**. Hashes antigos são convertidos sozinhos no próximo login certo. Mínimo de 8 e máximo de 128 caracteres, com bloqueio das senhas mais comuns. Senha nunca vai para log nem banco em texto puro. |
| **Tentativas** | 5 erros seguidos bloqueiam a conta por 15 minutos e cada IP pode tentar no máximo 20 vezes a cada 15 minutos. Vale para login, "esqueci minha senha" e "senha atual" na troca. Os contadores ficam no banco. Mensagem sempre genérica e tempo de resposta igual, exista a conta ou não. |
| **Sessão** | Guardada no servidor (o cookie leva só um token aleatório; o banco guarda o hash dele). Novo token a cada login. Expira após **30 min sem uso** ou **8 h no total**. Logout, troca/redefinição de senha e bloqueio derrubam as sessões no servidor. Cookie `Secure`, `HttpOnly`, `SameSite=Lax`. |
| **Permissões** | Toda rota exige login (menos login, "esqueci minha senha", login com Google e arquivos estáticos). Toda rota que altera dados exige admin **no servidor**. O app **não sobe** se alguma rota ficar sem essa proteção. O último admin não pode ser rebaixado, bloqueado nem excluído. |
| **Ataques web** | CSRF (Flask-WTF) em todo POST. Nenhuma alteração por GET. Templates com escape automático. SQL sempre com parâmetros. Validação de tamanho, formato e valores permitidos. Limite de 64 KB por requisição. Redirecionamento só para rotas internas. |
| **Cabeçalhos** | CSP sem scripts nem estilos inline (só arquivos do próprio site), HSTS, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy` e `Cache-Control: no-store` nas páginas e PDFs. A fonte é hospedada no próprio app (nada é carregado de terceiros). |
| **Configuração** | O app se recusa a iniciar sem uma `SECRET_KEY` forte. Modo debug só com `python app.py` no PC. Páginas de erro próprias, sem detalhes internos. |
| **Auditoria** | Logins certos e errados, bloqueios, senhas, usuários, funcionários, férias, horários e backups, com quem, quando (Brasília), IP e o quê. Tela **Auditoria** só para admin, com filtro por data e usuário. Arquivo `logs/app.log` com rotação (5 × 1 MB). |
| **Dados (LGPD)** | Guarda só o necessário: nome, cargo, setor e datas de contrato dos funcionários; nome, login, e-mail e cargo dos usuários. Não há CPF nem dado sensível. Os PDFs trazem "Gerado por … em …" no rodapé. |

## Rodar os testes

Na pasta do projeto, com o virtualenv ativo:

```bash
python -m unittest discover -s tests -v
```

São 109 testes cobrindo todas as rotas (sem login → login; visualizador → 403 nas rotas de admin),
limite de tentativas, sessão, senhas, cabeçalhos, XSS, validação, Google, auditoria, backup e
os fluxos que já existiam (férias, horários, PDFs).

## Criar o primeiro admin (ou recuperar o acesso)

O admin principal continua sendo o `ADMIN_USER` + `ADMIN_PASSWORD_HASH` do `.env`. Para criar um
administrador **no banco**, ou redefinir a senha de um, pelo terminal do servidor:

```bash
cd ~/ephen
workon ephen
flask --app app criar-admin
```

O comando pede o e-mail, o nome e a senha (que não aparece na tela). Se o e-mail já existir, ele
redefine a senha, libera a conta e a torna admin.

Conta bloqueada por tentativas erradas:

```bash
flask --app app desbloquear email@exemplo.com
```

## Backup

- **Automático:** o script `backup.py` faz uma cópia consistente (API de backup do SQLite), com
  data e hora no nome, e guarda os **14 mais recentes**. Os arquivos ficam em `BACKUP_DIR`
  (padrão: `backups/` dentro do projeto).
- **Manual:** botão **Baixar backup** na tela Usuários (só admin, registrado na auditoria).

Para testar o script:

```bash
~/.virtualenvs/ephen/bin/python ~/ephen/backup.py
```

### Restaurar um backup

1. Na aba **Web** do PythonAnywhere, clique em **Disable** (para ninguém gravar durante a troca).
2. No Bash console:

   ```bash
   cd ~/ephen
   cp dados.db dados.db.antes-da-restauracao      # guarda o atual, por segurança
   rm -f dados.db-wal dados.db-shm
   cp backups/dados_2026-11-29_03-00-00.db dados.db   # troque pelo arquivo desejado
   ```

   (Se você usa `SQLITE_PATH` em outra pasta, troque `dados.db` por esse caminho.)
3. Na aba **Web**, clique em **Enable** e depois em **Reload**.
4. Confira as telas. Se estiver tudo certo, apague o `dados.db.antes-da-restauracao`.

## Dependências

As versões estão fixas no `requirements.txt` (PythonAnywhere) e no `requirements-cloudrun.txt`
(Cloud Run). Para procurar vulnerabilidades conhecidas:

```bash
pip install pip-audit
pip-audit -r requirements.txt
```

Para atualizar: troque a versão no `requirements.txt`, rode `pip install -r requirements.txt`,
rode os testes e o `pip-audit` de novo antes de publicar.
