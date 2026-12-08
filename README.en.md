# Ephen — Employee Manager

[Português](README.md) · **English**

A web app for small teams (up to ~30 people) to manage employees' **contracts, vacations and work
schedules** in one place, with access control and a history of every change.

Built on my own initiative to organize staff management at the public-sector office where I am an intern.
This is the public version, with fictitious data.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)
![SQLite | PostgreSQL](https://img.shields.io/badge/database-SQLite%20%7C%20PostgreSQL-4169E1)
![Tests](https://img.shields.io/badge/tests-187%20passing-2E9E5B)
![MIT License](https://img.shields.io/badge/license-MIT-5B3FA8)

![Dashboard](docs/prints/02-painel.png)

> The user interface is in Brazilian Portuguese, and the business rules follow Brazilian public-sector
> practice (for example, the employment types *Estagiário* = intern, *PSS* = fixed-term public hire and
> *Contratado* = contracted staff).

## The problem

Staff management used to live in a "Contracts and Vacations" spreadsheet: rules that depended on formulas and
on someone remembering to update them, contracts expiring unnoticed, vacations calculated by hand and schedule
swaps arranged informally. Ephen runs those rules automatically, highlights what needs attention and lets
several people check the data without the risk of deleting something by accident.

## Features

- **Employees and contracts:** records with role and department; contract renewal with history
  (Contract 1, Renewal 1...); people who leave are deactivated, not deleted; alerts for contracts ending within
  60 days.
- **Single profile page:** details and contract, weekly schedule, vacation balance and a to-do list on one page,
  with in-place editing of each section.
- **Vacations:** created automatically at the end of the contract; automatic status (*Waiting* for the first
  6 months, then *Pending*); option to split into 15 + 15 days; **balance carried over between renewals**
  (15 days for every 6 full months worked).
- **Schedules:** Monday-to-Friday grid with lunch break and weekly hours; lunch rules by employment type
  (fixed-term and contracted staff: 1 h, deducted; interns working more than 4 h: 30 min, counted as worked).
- **Lunch roster per department:** shows who is available in each time slot, warns when a department drops
  below its minimum staffing and suggests lunch groups automatically.
- **Schedule adjustments with approval:** "Change schedule" (change days of one week) and "Swap with a
  colleague" (same day, or across two days with compensation), always keeping the weekly hours; only interns
  and contracted staff, and swaps only between the same employment type; interns' days must be 4 h or 8 h;
  requests with a detail page, approval, rejection with a reason and cancellation by the requester; search in
  the request list.
- **Dashboard:** indicators, breakdown by department and role, and a 12-month vacation calendar.
- **PDF export** of every screen, one-click **database backup** and an **audit log** of who did what.
- **Users:** administrator and viewer roles; sign-in by username or with Google (optional).

## Screens

| | |
|---|---|
| ![Sign-in](docs/prints/01-login.png) | ![Employees](docs/prints/03-funcionarios.png) |
| ![Employee profile](docs/prints/04-perfil.png) | ![Vacations](docs/prints/05-ferias.png) |
| ![Schedules](docs/prints/06-horarios.png) | ![Lunch roster](docs/prints/07-escala-almoco.png) |
| ![Change schedule](docs/prints/08-trocar-horario.png) | ![Swap with a colleague](docs/prints/09-troca-com-colega.png) |

Detail of an adjustment request: [docs/prints/10-pedido.png](docs/prints/10-pedido.png).

## Tech stack

| Part | What it uses |
|---|---|
| Back end | Python 3.10+, Flask (Blueprints), plain parameterized SQL |
| Database | SQLite (default) or PostgreSQL (`DATABASE_URL`) |
| Front end | Hand-written HTML and CSS (Jinja), vanilla JavaScript, no framework; responsive |
| PDF | fpdf2 |
| Security | argon2 (passwords), Flask-WTF (CSRF), Authlib (Google sign-in, optional) |
| Tests | unittest: **187 tests** |

Business rules live in pure functions that are easy to test: `regras.py` (contracts and vacations),
`regras_ferias.py` (vacation balance), `regras_horario.py` (lunch, weekly hours and roster) and
`regras_ajuste.py` (schedule adjustments and swaps).

## Running it locally

Requires Python 3.10 or newer.

```bash
git clone https://github.com/DiBlusa/gestor-de-equipes.git
cd gestor-de-equipes
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Demo data

```bash
python seed_demo.py
```

Creates, in a new database (`dados.db`), 25 fictitious employees with contracts, vacations, schedules and
adjustment requests, plus two demo accounts. The script never deletes anything: if the database already has
employees, it stops.

### Start the app

```bash
python app.py
```

Open http://localhost:8080 and sign in with one of the demo accounts:

| Account | Username | Password |
|---|---|---|
| Administrator | `admin.demo` | `Demo#Ephen2026` |
| Viewer | `visualizador.demo` | `Visor#Ephen2026` |

These passwords are for the local demo only. When run with `python app.py` (local test mode), the app
generates a temporary secret key by itself. For real use, copy `.env.exemplo` to `.env`, generate the key and
the admin password hash with `python gerar_hash.py`, and follow the
[deployment guide](docs/PUBLICACAO.md) (in Portuguese).

The organization name shown in the header, on the sign-in page and in PDFs comes from the `NOME_ORGANIZACAO`
environment variable (default: "Organização Exemplo").

### Tests

```bash
python -m unittest discover -s tests -v
```

## Security

- **Passwords** hashed with argon2id, a strong-password policy and a 15-minute account lock after 5 failed
  attempts in a row.
- **Server-side sessions**, with HttpOnly and SameSite cookies, HTTPS-only outside local test mode.
- **CSRF** protection on every form and on every request that writes data.
- Strict **CSP** (`script-src 'self'`, no inline scripts) and security headers on every response.
- **Role-based access control (RBAC):** administrator and viewer; every route has its own decorator, and a
  startup check refuses to run the app if any route is left unprotected.
- **Server-side validation** of everything (JavaScript only helps the interface), SQL always parameterized and
  HTML escaped in templates.
- **Audit log** of sign-ins, changes and decisions: who, when and from which IP.
- Sensitive settings only through environment variables; no secrets in the code.

More details in [docs/SEGURANCA.md](docs/SEGURANCA.md) (in Portuguese).

## Author

**Mateus Coelho Assunção**

- GitHub: [github.com/DiBlusa](https://github.com/DiBlusa)
- LinkedIn: [linkedin.com/in/diblusa](https://www.linkedin.com/in/diblusa/)

## License

Released under the MIT License. See [LICENSE](LICENSE).

The Inter font is distributed under the SIL Open Font License; see [static/fonts/OFL-Inter.txt](static/fonts/OFL-Inter.txt).
