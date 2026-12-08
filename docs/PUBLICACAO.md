# Guia de configuração e publicação

Passo a passo para configurar o **Ephen — Gerenciador de Funcionários** e publicá-lo no
PythonAnywhere (gratuito, SQLite) ou no Cloud Run (PostgreSQL). Para a visão geral do
projeto, veja o [README](../README.md).

- [Usuários e permissões](#usuários-e-permissões)
- [Configuração (arquivo `.env`)](#configuração-arquivo-env)
- [1. Rodar no seu PC (WSL)](#1-rodar-no-seu-pc-wsl)
- [2. Publicar no PythonAnywhere](#2-publicar-no-pythonanywhere-plano-gratuito)
- [3. Login com Google](#3-login-com-google-opcional)
- [4. Publicar no Cloud Run](#4-publicar-no-cloud-run-postgresql)
- [5. Usar na intranet (rede da organização)](#5-usar-na-intranet-rede-da-organização)
- [6. Usar só no seu PC (no dia a dia)](#6-usar-só-no-seu-pc-no-dia-a-dia)
- [Trocar a senha do admin principal](#trocar-a-senha-do-admin-principal)
- [Como testar as permissões](#como-testar-as-permissões)
- [Cuidados](#cuidados)

---

## Usuários e permissões

| Nível | Pode |
|---|---|
| **Administrador** | Tudo: adicionar/editar/desativar/reativar funcionários, mudar férias e horários, criar/bloquear/promover usuários, redefinir senhas, ver a auditoria, baixar backup, exportar PDF. |
| **Visualizador** | Só **ver** Consulta, Funcionários, Férias e Horários e **exportar os PDFs**. Não altera nada. |

- **Admin principal:** o usuário `ADMIN_USER` com a senha do `ADMIN_PASSWORD_HASH` (no `.env`). Sempre consegue entrar, mesmo que o banco não tenha contas, e não pode ser bloqueado nem rebaixado.
- **Login:** cada conta entra com um login formado pela **primeira letra do nome + o último sobrenome**, sem acento (Carlos Eduardo Conceição → `cconceicao`). Se já existir, ganha um número (`cconceicao2`). Sufixos como Filho, Júnior e Neto são ignorados. O admin pode digitar outro login ao criar a conta. O login aparece na tela Usuários. O e-mail também é aceito no campo de login e é ele que liga a conta ao "Entrar com Google".
- **Contas novas** só são criadas por um admin, em **Usuários → Novo usuário**. O sistema gera uma **senha temporária** (mostrada uma única vez) e a pessoa precisa trocá-la no primeiro acesso. Quem esquecer a senha usa "Esqueci minha senha" e o admin vê o pedido na tela Usuários.
- As permissões são conferidas **no servidor**: um visualizador que digitar a URL ou mandar um POST direto recebe **403 "Você não tem permissão para isso"**. Se alguém criar uma rota nova que altera dados e esquecer o `@admin_obrigatorio` (de `web.py`), o app se recusa a subir. As telas ficam em `rotas/`, um arquivo por assunto.

---

## Configuração (arquivo `.env`)

Toda a configuração fica num arquivo `.env` na pasta do projeto (ele **nunca** vai para o GitHub):

```bash
cp .env.exemplo .env
python gerar_hash.py      # pede a senha do admin e imprime SECRET_KEY e ADMIN_PASSWORD_HASH
nano .env                 # cole as duas linhas; Ctrl+O salva, Ctrl+X sai
```

| Variável | Para quê |
|---|---|
| `SECRET_KEY` | **Obrigatória** (fora do modo debug). Assina os cookies de login. Se faltar, o app para com uma mensagem clara. |
| `ADMIN_USER` | Usuário do admin principal (padrão `admin`). |
| `ADMIN_PASSWORD_HASH` | Hash da senha do admin principal. Use **aspas simples** em volta (o hash tem `$`). |
| `SESSION_COOKIE_SECURE` | `true` quando o site é aberto por HTTPS (PythonAnywhere, Cloud Run); `false` no PC e na intranet sem HTTPS. |
| `ATRAS_DE_PROXY` | Padrão `true` (PythonAnywhere e Cloud Run ficam atrás de um proxy). Use `false` na intranet, onde o app recebe as conexões direto. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Login com Google (opcional). Vazios = botão escondido. |
| `SQLITE_PATH` | Opcional. Caminho do banco SQLite. Padrão: `dados.db` na pasta do projeto. |
| `DATABASE_URL` | Opcional. Se definida, usa PostgreSQL em vez de SQLite. |

Variáveis definidas no ambiente (como no Cloud Run) têm prioridade sobre o `.env`.

---

## 1. Rodar no seu PC (WSL)

Use isto para **testar** no seu computador. Só você acessa, pelo endereço `localhost`. Para usar o app de verdade só neste computador, veja a [seção 6](#6-usar-só-no-seu-pc-no-dia-a-dia).

Abra o **Ubuntu** (WSL) e entre na pasta do projeto. Se ele estiver numa pasta do Windows, o caminho começa com `/mnt/c/`:

```bash
cd /mnt/c/Users/SEU_USUARIO_WINDOWS/dev/projects/ephen
```

Na primeira vez, crie o virtualenv e instale as dependências:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Depois, para abrir o app:

```bash
source .venv/bin/activate        # se o prompt ainda não começa com (.venv)
ADMIN_PASSWORD=123 python app.py
```

Abra http://localhost:8080 **no navegador do Windows** (o WSL repassa o endereço) e entre com `admin` / `123`. Os dados ficam no arquivo `dados.db`. Para parar o app, aperte **Ctrl+C** no terminal.

`ADMIN_PASSWORD` (senha em texto puro) e a falta de `SECRET_KEY` só são aceitos no `python app.py` (modo debug), para testar. Se preferir uma senha fixa também no PC, crie o `.env` como na seção [Configuração](#configuração-arquivo-env), com `SESSION_COOKIE_SECURE=false`. Quando o `.env` tem `ADMIN_PASSWORD_HASH`, o `ADMIN_PASSWORD` é ignorado.

Para testar como no PythonAnywhere (pelo WSGI, sem modo debug):

```bash
python -c "from wsgi import application; print('ok')"
```

Para rodar os testes automáticos:

```bash
python -m unittest discover -s tests
```

---

## 2. Publicar no PythonAnywhere (plano gratuito)

O plano gratuito dá um site `https://SEU_USUARIO.pythonanywhere.com` com HTTPS, 512 MB de disco e banco SQLite. Ao longo do passo a passo, troque:

- `SEU_USUARIO` pelo seu usuário do PythonAnywhere;
- `SEU_USUARIO_GITHUB` pelo seu usuário do GitHub.

### 2.1. Colocar o código no GitHub (no WSL, uma vez só)

1. Crie uma conta em https://github.com, se ainda não tiver.
2. Crie o repositório: https://github.com/new → nome `ephen` → marque **Private** → **não** marque "Add a README" → **Create repository**.
3. No WSL, dentro da pasta do projeto (o repositório local já existe, com o primeiro commit):

   ```bash
   cd /mnt/c/Users/SEU_USUARIO_WINDOWS/dev/projects/ephen
   git status        # CONFIRA: .env, dados.db e .venv NÃO podem aparecer na lista
   git remote add origin https://github.com/SEU_USUARIO_GITHUB/ephen.git
   git push -u origin main
   ```

   Se for um projeto novo, sem repositório local, antes disso rode `git init -b main`,
   `git add .` e `git commit -m "Primeira versão"`.

   O GitHub não aceita a senha da conta no `git push`. Quando ele pedir a senha, cole um **token**: GitHub → foto → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token** → em *Repository access* escolha só `Ephen` → em *Permissions* → *Contents* marque **Read and write** → gere e copie (ele só aparece uma vez).

### 2.2. Baixar o código no PythonAnywhere

1. Crie a conta gratuita em https://www.pythonanywhere.com (plano **Beginner**).
2. Vá em **Consoles** → **Bash**. Abre um terminal no servidor.
3. Clone o repositório:

   ```bash
   cd ~
   git clone https://github.com/SEU_USUARIO_GITHUB/ephen.git ephen
   ```

   O `ephen` no final é o nome da pasta. Sem ele, o git criaria `~/Ephen` (com E maiúsculo, igual ao nome do repositório), e os caminhos dos próximos passos, que usam `/home/SEU_USUARIO/ephen`, não iriam bater. No Linux, maiúsculas e minúsculas fazem diferença.

   Como o repositório é privado, ele pede usuário e senha: use o usuário do GitHub e, como senha, um token (pode ser o mesmo do passo anterior, ou um novo só com *Contents: Read-only*). O código fica em `/home/SEU_USUARIO/ephen`.

### 2.3. Criar o virtualenv e instalar as dependências

Ainda no Bash console:

```bash
ls /usr/bin/python3.*                   # veja as versões disponíveis (ex.: 3.12)
mkvirtualenv ephen --python=/usr/bin/python3.12
cd ~/ephen
pip install -r requirements.txt
```

Depois do `mkvirtualenv`, o prompt começa com `(ephen)`. Se você fechar o console e abrir outro, rode `workon ephen` para voltar a usar o virtualenv. Anote a versão do Python que usou: a web app tem que usar **a mesma**.

### 2.4. Criar o `.env` no servidor

```bash
cd ~/ephen
cp .env.exemplo .env
python gerar_hash.py          # digite a senha do admin (2x)
nano .env
```

No `nano`, deixe assim (com os valores que o `gerar_hash.py` imprimiu):

```
SECRET_KEY=a-chave-que-o-gerar_hash-imprimiu
ADMIN_USER=admin
ADMIN_PASSWORD_HASH='o-hash-que-o-gerar_hash-imprimiu'
SESSION_COOKIE_SECURE=true
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

Salve com **Ctrl+O**, **Enter** e saia com **Ctrl+X**. Teste se está tudo certo:

```bash
python -c "from wsgi import application; print('ok')"
```

Se aparecer `ok`, siga. Se aparecer `SECRET_KEY não definida`, o `.env` não foi salvo ou está com o nome errado.

### 2.5. Criar a web app (aba Web)

1. Abra a aba **Web** → **Add a new web app** → **Next**.
2. Escolha **Manual configuration** (não escolha "Flask") → escolha **a mesma versão do Python** do virtualenv (ex.: Python 3.12) → **Next**.
3. Na página da web app, preencha:
   - **Source code:** `/home/SEU_USUARIO/ephen`
   - **Working directory:** `/home/SEU_USUARIO/ephen`
   - **Virtualenv:** `/home/SEU_USUARIO/.virtualenvs/ephen`
4. Em **WSGI configuration file**, clique no link `/var/www/SEU_USUARIO_pythonanywhere_com_wsgi.py`. **Apague tudo** que estiver lá e cole exatamente isto (trocando `SEU_USUARIO`):

   ```python
   import sys

   PASTA = "/home/SEU_USUARIO/ephen"
   if PASTA not in sys.path:
       sys.path.insert(0, PASTA)

   # O wsgi.py do projeto carrega o .env e cria o app.
   from wsgi import application  # noqa: F401
   ```

   Clique em **Save** (canto superior direito) e volte para a aba **Web**.
5. Em **Static files**, clique em *Enter URL* / *Enter path* e cadastre:
   - **URL:** `/static/`
   - **Directory:** `/home/SEU_USUARIO/ephen/static`
6. Em **Security**, ative **Force HTTPS**.
7. Clique no botão verde **Reload SEU_USUARIO.pythonanywhere.com** no topo.

Abra `https://SEU_USUARIO.pythonanywhere.com` e entre com `admin` e a senha que você digitou no `gerar_hash.py`.

### 2.6. Atualizar depois de mudar o código

No WSL:

```bash
git add .
git commit -m "Descreva a mudança"
git push
```

No PythonAnywhere (Bash console):

```bash
cd ~/ephen
git pull
workon ephen
pip install -r requirements.txt   # só precisa se o requirements.txt mudou
```

Depois, na aba **Web**, clique em **Reload**. O `dados.db` e o `.env` do servidor não são afetados pelo `git pull` (eles não estão no GitHub).

### 2.7. Onde ver erros

Aba **Web** → seção **Log files**:

- **Error log** (`SEU_USUARIO.pythonanywhere.com.error.log`): erros do Python. Role até o **final** do arquivo: o erro mais recente fica embaixo. Se o site mostrar "Something went wrong", é aqui que está o motivo (por exemplo, `SECRET_KEY não definida`).
- **Server log**: mostra quando o app reinicia.

### 2.8. Renovar a web app (plano gratuito)

No plano gratuito, a web app **é desligada se não for renovada**. Na aba **Web**, clique no botão **"Run until … from today"** de vez em quando (o PythonAnywhere manda um e-mail avisando antes de vencer). Os dados não se perdem: basta clicar e dar **Reload**.

### 2.9. Backup

- **Automático (recomendado):** na aba **Tasks**, em *Scheduled tasks*, crie uma tarefa diária (o plano gratuito permite uma), por exemplo às 03:00 UTC, com o comando:

  ```
  /home/SEU_USUARIO/.virtualenvs/ephen/bin/python /home/SEU_USUARIO/ephen/backup.py
  ```

  Ela guarda os **14 backups mais recentes** em `~/ephen/backups/` (ou em `BACKUP_DIR`, se definido no `.env`).
- **Manual:** na tela **Usuários** (só admin), clique em **Baixar backup**. Guarde o arquivo em lugar seguro: ele tem dados pessoais.
- **Restaurar:** passo a passo em [SEGURANCA.md](SEGURANCA.md#restaurar-um-backup).

### Limitações do plano gratuito

- **Internet de saída limitada** a uma lista de sites permitidos. O GitHub e o PyPI estão nela. Os endereços do Google costumam estar, mas se o login com Google for bloqueado, o app mostra "Login com Google indisponível no momento" e o login com usuário e senha continua funcionando.
- **CPU limitada**: os PDFs são pequenos e saem em menos de um segundo, então não pesam.
- O banco é SQLite com modo WAL, que aguenta tranquilamente uns 5 acessos ao mesmo tempo.

---

## 3. Login com Google (opcional)

Sem `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`, o botão "Entrar com Google" simplesmente não aparece.

Como funciona:

- Só entra quem **já tem conta criada por um admin** com aquele e-mail. Conta Google desconhecida é recusada e não cria usuário.
- No primeiro login pelo Google, a conta Google fica vinculada; a pessoa passa a poder entrar dos dois jeitos.
- Só e-mails **verificados** pelo Google são aceitos.

### Criar o OAuth Client no Google Cloud Console

1. Abra https://console.cloud.google.com e selecione (ou crie) um projeto no seletor do topo.
2. No menu ☰, vá em **APIs e serviços** → **Tela de consentimento OAuth** (em algumas contas aparece como **Google Auth Platform**) → **Começar**:
   - **Nome do app:** "Gerenciador de Funcionários"; **e-mail de suporte:** o seu.
   - **Público (Audience):** **Externo**.
   - **Informações de contato:** o seu e-mail → concorde com a política → **Criar**.
3. Em **Público** (Audience): enquanto o app está em modo **Teste**, só os e-mails cadastrados em **Usuários de teste** conseguem entrar. Adicione os e-mails das pessoas, **ou** clique em **Publicar app** (como o app só pede nome e e-mail, não precisa de verificação do Google).
4. Vá em **Clientes** (ou **Credenciais** → **Criar credenciais** → **ID do cliente OAuth**):
   - **Tipo de aplicativo:** **Aplicativo da Web**.
   - **Nome:** "Gerenciador".
   - **URIs de redirecionamento autorizados** → **Adicionar URI**, uma para cada lugar onde o app roda:

     ```
     http://localhost:8080/login/google/callback
     https://SEU_USUARIO.pythonanywhere.com/login/google/callback
     https://funcionarios-xxxx.run.app/login/google/callback
     ```

     (Cadastre só as que for usar. A do Cloud Run é a URL que o `gcloud run deploy` mostrou.)
   - **Criar**.
5. Copie o **ID do cliente** e a **Chave secreta do cliente** para o `.env` (ou o `env.yaml` no Cloud Run):

   ```
   GOOGLE_CLIENT_ID=123456-abc.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   ```

6. Reinicie o app (no PythonAnywhere: **Reload** na aba Web).

Detalhes que costumam dar erro:

- A URI tem que ser **idêntica**, com `http` ou `https`, sem barra no final. No PC, abra o site como `http://localhost:8080` (não `127.0.0.1`), porque é esse endereço que está cadastrado.
- Erro `redirect_uri_mismatch` = a URI não está cadastrada exatamente assim. A tela de erro do Google mostra qual URI o app enviou; copie e cadastre.
- Mudanças no Console podem levar alguns minutos para valer.

---

## 4. Publicar no Cloud Run (PostgreSQL)

Continua funcionando como antes: quando `DATABASE_URL` está definida, o app usa PostgreSQL.

### 4.1. Criar o banco (Neon, gratuito)

1. Crie uma conta em https://neon.tech e um projeto (qualquer região nos EUA serve).
2. Copie a **connection string**. Ela é parecida com
   `postgresql://usuario:senha@ep-xxxx.us-east-2.aws.neon.tech/neondb?sslmode=require`

As tabelas são criadas sozinhas na primeira vez que o app sobe.

### 4.2. Publicar (pelo Cloud Shell)

1. No https://console.cloud.google.com, crie um projeto e ative o **faturamento** (o app fica no nível gratuito, mas o Google exige um cartão).
2. Abra o **Cloud Shell** (ícone `>_` no topo) e clone o repositório do GitHub.
3. Gere a senha e a chave: `python3 gerar_hash.py`.
4. Crie a configuração e preencha (a connection string do Neon, os valores gerados e `SESSION_COOKIE_SECURE: "true"`):

   ```bash
   cp env.exemplo.yaml env.yaml
   nano env.yaml
   ```

5. Publique (troque `SEU_PROJETO`):

   ```bash
   gcloud config set project SEU_PROJETO
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

   gcloud run deploy funcionarios \
     --source . \
     --region us-central1 \
     --allow-unauthenticated \
     --env-vars-file env.yaml \
     --max-instances 1 \
     --memory 512Mi
   ```

O PDF usa fpdf2 (100% Python), então o Dockerfile não precisa de pacotes do sistema. No PostgreSQL, o botão "Baixar backup" não aparece: use o histórico de restauração do Neon.

---

## 5. Usar na intranet (rede da organização)

Assim o app roda num computador da organização, e os outros computadores da mesma rede abrem pelo navegador (por exemplo, `http://192.168.0.50:8080`). Os dados não saem da rede, e não é preciso PythonAnywhere nem internet.

**O que precisa:**

- Um computador com **Windows 11** e WSL (Ubuntu) que **fique ligado** no horário de trabalho. Os outros só acessam enquanto ele estiver ligado e com o usuário logado.
- Um **IP fixo** para esse computador. Peça à TI para reservar o IP dele. Se o IP mudar, o endereço do app muda junto.
- Permissão de administrador no Windows, só para a configuração inicial (firewall).

> **Atenção:** na intranet o app usa **HTTP**, sem cadeado. As senhas passam pela rede sem criptografia, como em qualquer sistema interno sem certificado. Para usar HTTPS, é preciso um certificado emitido pela TI e um proxy (como o Caddy ou o nginx) na frente do app. O login com Google não funciona sem HTTPS: deixe os campos dele vazios.

### 5.1. Instalar no WSL

No Ubuntu do computador que vai servir o app. Use a pasta do Linux (`~`), que é mais rápida e mais segura para o banco SQLite do que `/mnt/c/`:

```bash
cd ~
git clone https://github.com/SEU_USUARIO_GITHUB/ephen.git ephen
cd ~/ephen
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt gunicorn
```

### 5.2. Criar o `.env`

```bash
cp .env.exemplo .env
python gerar_hash.py          # digite a senha do admin (2x)
nano .env
```

Deixe assim (com os valores que o `gerar_hash.py` imprimiu):

```
SECRET_KEY=a-chave-que-o-gerar_hash-imprimiu
ADMIN_USER=admin
ADMIN_PASSWORD_HASH='o-hash-que-o-gerar_hash-imprimiu'
SESSION_COOKIE_SECURE=false
ATRAS_DE_PROXY=false
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

- `SESSION_COOKIE_SECURE=false`: sem isso, o login não funciona por HTTP (o navegador descarta o cookie).
- `ATRAS_DE_PROXY=false`: sem isso, qualquer computador da rede poderia fingir outro IP e escapar do limite de tentativas de login.

### 5.3. Testar

```bash
cd ~/ephen
source .venv/bin/activate
gunicorn -w 2 -b 0.0.0.0:8080 wsgi:application
```

No navegador **do próprio computador**, abra http://localhost:8080 e entre com `admin`. Se funcionar, pare com **Ctrl+C** e siga.

### 5.4. Liberar o acesso pelos outros computadores

Por padrão, o WSL só atende o próprio computador. Para os outros computadores da rede enxergarem o app:

1. No Windows, abra a pasta do seu usuário (`C:\Users\SEU_USUARIO_WINDOWS`), crie o arquivo `.wslconfig` (sem extensão) e coloque:

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

2. Abra o **PowerShell como administrador** e rode:

   ```powershell
   wsl --shutdown
   New-NetFirewallRule -DisplayName "Ephen" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Domain,Private
   New-NetFirewallHyperVRule -Name "Ephen" -DisplayName "Ephen" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8080
   ```

   O primeiro comando reinicia o WSL com a rede nova. Os outros dois liberam a porta 8080 no firewall do Windows e no firewall do WSL.

3. Descubra o IP do computador: no PowerShell, rode `ipconfig` e anote o **Endereço IPv4** (ex.: `192.168.0.50`).

4. Suba o app de novo (passo 5.3) e, de **outro** computador da rede, abra `http://192.168.0.50:8080`.

Se não abrir: confira se a rede do Windows está como **Privada** ou **Domínio** (em Configurações → Rede), e não como Pública. Se a rede da organização bloquear conexões entre computadores, peça à TI para liberar a porta 8080 para o IP desse computador.

> **Windows 10** não tem o modo `mirrored`. Nele, use `netsh interface portproxy` para repassar a porta 8080 ao IP do WSL. Como esse IP muda a cada reinício, prefira Windows 11.

### 5.5. Ligar sozinho

Para não precisar abrir o terminal e rodar o `gunicorn` toda vez:

1. Ative o systemd no WSL. No Ubuntu, rode `sudo nano /etc/wsl.conf` e coloque:

   ```ini
   [boot]
   systemd=true
   ```

   Salve, rode `wsl --shutdown` no PowerShell e abra o Ubuntu de novo.

2. Crie o serviço do app com `sudo nano /etc/systemd/system/ephen.service` (troque `SEU_USUARIO_LINUX` pelo resultado do comando `whoami`):

   ```ini
   [Unit]
   Description=Ephen - Gerenciador de Funcionários
   After=network.target

   [Service]
   User=SEU_USUARIO_LINUX
   WorkingDirectory=/home/SEU_USUARIO_LINUX/ephen
   ExecStart=/home/SEU_USUARIO_LINUX/ephen/.venv/bin/gunicorn -w 2 -b 0.0.0.0:8080 wsgi:application
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

3. Ligue o serviço:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now ephen
   systemctl status ephen          # deve mostrar "active (running)"
   ```

4. O WSL desliga quando nenhum terminal está aberto. Para ele ficar ligado, abra o **Agendador de Tarefas** do Windows → **Criar Tarefa**:
   - **Disparadores:** *Ao fazer logon*.
   - **Ações:** *Iniciar um programa*. Programa: `wsl.exe`. Argumentos: `-d Ubuntu --exec sleep infinity`.
   - Marque **Oculto** na aba Geral.

   Reinicie o computador, faça login e teste o endereço de outro computador.

Comandos úteis:

```bash
sudo systemctl restart ephen     # reinicia o app (depois de atualizar ou mudar o .env)
sudo systemctl stop ephen        # para o app
journalctl -u ephen -n 50        # últimas mensagens e erros
```

### 5.6. Atualizar depois de mudar o código

```bash
cd ~/ephen
git pull
source .venv/bin/activate
pip install -r requirements.txt gunicorn   # só precisa se o requirements.txt mudou
sudo systemctl restart ephen
```

O `dados.db` e o `.env` não são afetados pelo `git pull`.

### 5.7. Backup

O banco fica em `~/ephen/dados.db`, **dentro do computador**. Se o disco der problema, os dados se perdem. Então:

- Crie um backup diário com o `crontab -e` (escolha o `nano` se ele perguntar) e acrescente a linha abaixo. Ela roda às 12:00, horário em que o computador costuma estar ligado:

  ```
  0 12 * * * /home/SEU_USUARIO_LINUX/ephen/.venv/bin/python /home/SEU_USUARIO_LINUX/ephen/backup.py
  ```

  Os backups ficam em `~/ephen/backups/` (os 14 mais recentes).
- De vez em quando, use **Usuários → Baixar backup** e guarde o arquivo **fora** desse computador (pasta de rede da organização, pen drive guardado em local seguro). Ele tem dados pessoais.
- **Restaurar:** passo a passo em [SEGURANCA.md](SEGURANCA.md#restaurar-um-backup).

---

## 6. Usar só no seu PC (no dia a dia)

Para usar o app **de verdade** num computador só, sem ninguém acessando pela rede. É a seção 5 sem a parte de rede: o app fica em `http://localhost:8080` e só esse computador abre.

Diferenças em relação à [seção 1](#1-rodar-no-seu-pc-wsl) (testes): aqui a senha do admin é fixa e forte (no `.env`), o app roda com o `gunicorn` e liga sozinho, e os backups vão para uma pasta do Windows.

### 6.1. Instalar e criar o `.env`

Siga os passos [5.1](#51-instalar-no-wsl) e [5.2](#52-criar-o-env) (instalar em `~/ephen` e criar o `.env`). No `.env`, acrescente também a pasta de backup, numa pasta do Windows (troque `SEU_USUARIO_WINDOWS`):

```
BACKUP_DIR=/mnt/c/Users/SEU_USUARIO_WINDOWS/Documents/ephen-backups
```

Assim os backups aparecem em **Documentos → ephen-backups** no Windows, e fica fácil copiá-los para um pen drive ou para a nuvem.

### 6.2. Testar

```bash
cd ~/ephen
source .venv/bin/activate
gunicorn -w 2 -b 0.0.0.0:8080 wsgi:application
```

Abra http://localhost:8080 no navegador do Windows e entre com `admin` e a senha que você digitou no `gerar_hash.py`. Pare com **Ctrl+C**.

**Não** faça o passo 5.4 (o `.wslconfig` com `mirrored` e as regras de firewall). Sem ele, o WSL só atende o próprio computador, mesmo com o `0.0.0.0` no comando.

### 6.3. Ligar sozinho

Siga o passo [5.5](#55-ligar-sozinho) (systemd, serviço `ephen` e Agendador de Tarefas). Depois disso, basta ligar o computador, fazer login e abrir http://localhost:8080. Dica: salve esse endereço nos favoritos do navegador.

Se preferir não deixar o app sempre ligado, pule o 5.5 e, quando for usar, abra o Ubuntu e rode o comando do 6.2. O app funciona enquanto o terminal estiver aberto.

### 6.4. Atualizar e fazer backup

- **Atualizar:** igual ao passo [5.6](#56-atualizar-depois-de-mudar-o-código).
- **Backup diário:** crie a tarefa do `crontab` do passo [5.7](#57-backup). Por causa do `BACKUP_DIR`, os backups vão para **Documentos → ephen-backups**. Como estão no mesmo computador, copie essa pasta para outro lugar de vez em quando (pen drive guardado em local seguro, pasta de rede).

---

## Trocar a senha do admin principal

O admin principal (o `admin` do `.env`) não tem a senha guardada no banco, então ela **não** muda pela tela do app. Você gera um hash novo e troca a linha `ADMIN_PASSWORD_HASH` do `.env`. Em todas as formas de uso, o começo é o mesmo:

1. Na pasta do projeto, com o virtualenv ativo, rode:

   ```bash
   python gerar_hash.py
   ```

   Digite a senha nova duas vezes. Nada aparece na tela enquanto você digita, e isso é normal.

2. Ele imprime duas linhas. **Use só a `ADMIN_PASSWORD_HASH`.** Não troque a `SECRET_KEY`: se trocar, todo mundo que estiver logado é deslogado.

3. Abra o `.env` (`nano .env`), troque o valor de `ADMIN_PASSWORD_HASH` pelo novo, **com as aspas simples**, e salve (**Ctrl+O**, **Enter**, **Ctrl+X**).

4. Reinicie o app, conforme a forma de uso:

| Onde | Pasta e virtualenv | Como reiniciar |
|---|---|---|
| **PythonAnywhere** | `cd ~/ephen` e `workon ephen` | Aba **Web** → botão verde **Reload**. |
| **PC para testes (WSL, seção 1)** | pasta do projeto e `source .venv/bin/activate` | **Ctrl+C** no terminal do app e `python app.py` de novo. Se você usa `ADMIN_PASSWORD=...` em vez do `.env`, basta trocar o valor no comando. |
| **Intranet** ou **só no PC** (seções 5 e 6) | `cd ~/ephen` e `source .venv/bin/activate` | `sudo systemctl restart ephen` (ou **Ctrl+C** no `gunicorn` e rode de novo, se não usa o serviço). |
| **Cloud Run** | pasta do projeto no Cloud Shell (`python3 gerar_hash.py`) | Troque o valor no `env.yaml` (entre **aspas duplas**) e rode o `gcloud run deploy` da seção 4.2 de novo. |

A senha nova vale a partir do reinício, e a antiga para de funcionar no mesmo momento.

As **outras contas**, inclusive outros administradores, trocam a senha pela tela do app (**Minha conta · Alterar senha**, no menu), ou um admin redefine a senha delas em **Usuários**.

---

## Como testar as permissões

Há 109 testes automáticos (`python -m unittest discover -s tests -v`, veja [SEGURANCA.md](SEGURANCA.md)). Para conferir à mão:

1. Entre como admin, vá em **Usuários → Novo usuário** e crie uma conta de teste como **Visualizador**. Anote o login e copie a senha temporária.
2. Numa janela anônima, entre com esse login: o sistema pede para criar uma senha nova antes de qualquer coisa.
3. Crie a senha nova.
4. Com a conta de teste: o menu mostra o nível **Visualizador**, sem o item Usuários e sem botões de editar. Os **Exportar PDF** funcionam.
5. Digite `/funcionarios/novo` na barra de endereço → "Você não tem permissão para isso".
6. POST direto: ainda como visualizador, aperte **F12** → aba **Console** e cole:

   ```js
   fetch('/funcionarios/novo', {method: 'POST', body: new URLSearchParams({
     csrf: document.querySelector('input[name=csrf]').value,
     nome: 'Invasor', inicio_contrato: '2026-01-01', fim_contrato: '2026-12-31'
   })}).then(r => console.log('status:', r.status))
   ```

   Deve imprimir `status: 403`, e "Invasor" não aparece em Funcionários.

---

## Cuidados

- **Nunca** suba o `.env`, o `env.yaml` ou o `dados.db` para o GitHub (já estão no `.gitignore`). Antes do primeiro `git push`, confira com `git status`.
- O app guarda dados pessoais de funcionários: use uma senha forte para o admin, aprove só quem você conhece e faça backups.
- Para trocar a senha do admin principal, veja [Trocar a senha do admin principal](#trocar-a-senha-do-admin-principal). Trocar a `SECRET_KEY` desloga todo mundo.
