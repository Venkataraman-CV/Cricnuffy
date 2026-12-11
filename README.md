# Cricnuffy

Cricnuffy cricket statistics site: you ask a question in plain English and it answers with a table, chart, or sentence drawn from a ball-by-ball archive. Unlike a dashboard of pre-computed leaderboards; based on the query every answer is computed on the fly where a language model writes the SQL, runs it read-only against a database, and a second layer of model decides how to present the result.

Ask things like "Shivnarine Chanderpaul's career Test batting average" or "Steven Smith's runs in his last 8 Test innings" and get back figures plus the SQL that produced them, with a correction form to steer a rerun when something looks off.

## Features

- **Natural-language queries** - type a cricket question or a required stat in plain English.
- **Three answer shapes** - text, data table, or interactive chart (bar / line / scatter), chosen automatically
- **Read-only archive** - the database is opened `mode=ro`; generated SQL can never modify the match archive
- **Correction loop** - tell the app what to change and it reruns the query with your feedback
- **Pixel-art interface** - blocky borders, hard offset shadows, a batsman-taking-guard loader, and a flapping scoreboard masthead; questions and answers use IBM Plex Sans and numeric table cells use IBM Plex Mono, so the figures stay readable
- **Deployment-ready** - Flask dev server or `gunicorn` via `wsgi.py`, configured entirely through environment variables

## Quick Start

Requires Python 3.10+ and a Gemini API key (the two LLM calls both use Gemini).

```bash
# Clone and enter the repo
git clone https://github.com/venkat/cricnuffy.git   # adjust the URL as needed
cd cricnuffy

# Create a virtualenv and install runtime deps
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Copy the example env file and add your Gemini key and Turso credentials
cp .env.example .env
# edit .env and set GEMINI_API_KEY=your_key
# TURSO_DB_URL=libsql://your-db.turso.io
# TURSO_AUTH_TOKEN=your_token

# Run the app
python app.py
```

Open <http://127.0.0.1:5000>. Ask a question, then try the correction form if you want to steer the answer.

### Production

```bash
gunicorn --workers 2 --threads 4 --timeout 120 wsgi:app
```

See the `wsgi.py` docstring for the exact command.

## How to Run

| Step | Command | Purpose |
|------|---------|---------|
| 1 | `cp .env.example .env` | Create your local env file |
| 2 | Edit `.env`, set `GEMINI_API_KEY` | Required - both LLM calls use Gemini |
| 2b | Edit `.env`, set `TURSO_DB_URL` and `TURSO_AUTH_TOKEN` | Required - the app reads the Turso database |
| 3 | `source .venv/bin/activate && pip install -r requirements.txt` | Install runtime dependencies |
| 4 | `python app.py` | Start the Flask dev server on `localhost:5000` |

The app reads exactly one database (hosted on Turso) and never writes to disk while running, so a deployment only needs the code, the `static/` and `templates/` folders, `GEMINI_API_KEY`, `TURSO_DB_URL` and `TURSO_AUTH_TOKEN`.

## Architecture

```mermaid
graph TD
    Browser[Browser] -->|POST /ask| Flask[Flask app - app.py]
    Flask --> Config[config.py - DB_PATH, HOST, PORT, debug]
    Flask --> Pipeline[pipeline.py - answer_question]

    subgraph "Two LLM calls (Gemini)"
      Pipeline --> QP[llm_call_1_prototype - SQL query plan]
      Pipeline --> OP[llm_call_2_prototype - output plan: text/table/chart]
    end

    QP --> SQL[SQL text]
    SQL --> DB[dbconn.py - read-only SQL on cricket.db]
    DB --> PP[call1_pp.py - post-processing stats functions]
    PP --> OP
    OP --> Chart[chart_renderer.py - Plotly figures]

    Pipeline --> Result[result dict: status, rows, chart_options, sql]
    Result --> Flask
    Flask --> Templates[templates/index.html - pixel-art UI]
    Templates -->|GET /plotly.min.js| Flask
```

**Data flow.** A question hits `Flask → pipeline.answer_question`. The query planner (`llm_call_1`) turns it into SQL plus optional post-processing steps. `dbconn` runs that SQL read-only against `cricket.db`. Any post-processing (rolling averages, streaks, conversion rates, etc.) runs via `call1_pp` over `stats_funcs`. The output planner (`llm_call_2`) then chooses text / table / chart and picks axes. For charts, `chart_renderer` builds Plotly figures served client-side; Flask renders `templates/index.html`, which redraws the chart when you switch between bar / line / scatter.

**Key files:**

| File | Role |
|------|------|
| `app.py` | Flask app: routes, Plotly bundle served from memory, creates the WSGI app |
| `wsgi.py` | Production entry point: `gunicorn wsgi:app` |
| `config.py` | All runtime settings, overridable via environment variables |
| `pipeline.py` | Orchestrates the full question → answer pipeline |
| `llm_call_1_prototype.py` | Gemini query planner: SQL + post-processing plan |
| `llm_call_2_prototype.py` | Gemini output planner: text / table / chart decision |
| `call1_pp.py` | Runs post-processing functions from `stats_funcs.py` |
| `stats_funcs.py` | Career stats: streaks, rolling averages, conversion rates, bowling metrics |
| `dbconn.py` | Read-only SQLite execution (`mode=ro`) |
| `chart_renderer.py` | Pixel-themed Plotly figures and standalone chart HTML |
| `templates/index.html` | The pixel-art UI (query form, chart, table, correction form) |
| `static/style.css` | Pixel-art stylesheet |

## Configuration

All settings come from the environment, with sensible defaults shown in `.env.example`.

| Variable | Default | Meaning |
|----------|---------|---------|
| `GEMINI_API_KEY` | *(required)* | Gemini API key used by both LLM calls |
| `TURSO_DB_URL` | *(required)* | Turso database URL (`libsql://` or `https://`; WebSocket URLs are converted) |
| `TURSO_AUTH_TOKEN` | *(required)* | Turso auth token for that database |
| `CRICNUFFY_CHART_DIR` | `charts/` | Where CLI chart writes land (web app never writes here) |
| `HOST` | `127.0.0.1` | Bind address |
| `PORT` | `5000` | Port to listen on |
| `CRICNUFFY_DEBUG` | `0` | Flask debug mode (`1`/`true`/`yes` to enable) |
| `RATELIMIT_ENABLED` | `1` | IP-based rate limiting on `/ask` (`1`/`true`/`yes` to enable) |
| `RATELIMIT_MAX` | `30` | Max questions per IP per window |
| `RATELIMIT_WINDOW` | `60` | Window length in seconds |
| `MAX_RESULT_ROWS` | `1000` | Rows rendered for a table/chart answer; the rest are counted, not shown |
| `STATIC_CACHE_SECONDS` | `86400` | How long browsers may reuse `style.css`, fonts and `plotly.min.js` |

Create `.env` from `.env.example` and set `GEMINI_API_KEY`, `TURSO_DB_URL` and `TURSO_AUTH_TOKEN`.

## Improvements

Recent work has hardened and restyled the site:

- **Read-only by default** - `dbconn.run_sql` refuses anything that is not a single `SELECT`/`WITH` statement before it reaches Turso, so LLM-generated SQL cannot alter the archive (`config.py:require_database` fails loudly at startup if the database settings are missing rather than on the first ask).
- **Two-model pipeline** - query planning (`llm_call_1`) and output planning (`llm_call_2`) are separate, with SQL retry (up to 3 attempts) and plan repair so bad column names or unchartable axes degrade gracefully to a table.
- **Pixel-art restyle** - `templates/index.html` and `static/style.css` use a cream-paper / maroon / dark-green palette with hard offset shadows, a flapping scoreboard masthead, and a batsman-taking-guard loader drawn from a pixel map.
- **Chart switching** - results can be viewed as bar / line / scatter client-side via Plotly, served from memory so nothing is written to disk during a request.

## Features Yet to Arrive

- **Authentication / user accounts** - currently single-user with no login
- **Saved queries** - no way to bookmark or revisit a past answer
- **Export** - copy/paste only; no CSV or image download for tables and charts
- **More formats and up to date archive** - Test-only today and has reliable data for the period 2004-2026; ODIs and T20s would need new tables in the archive
- **Full-text player search** - you need to know a player's name to ask about them
- **Cached answers** - every question re-runs the LLM calls; no result caching yet
- **Superimposing different statistics** - Two statistics cant be shown in a single graph (Example: Strike rate and Average together.)
- **Mobile optimizations** - usable on phones but designed for desktop

## Deployment Status

Deployment is not live yet. When it is, this placeholder becomes the website link:

**[https://cricnuffy-aw8c.onrender.com](#)**

Until then, run locally per the Quick Start above.

## Troubleshooting

**`Database not found at …`** - Set `CRICNUFFY_DB` to point at `cricket.db`, or run from the repo root so the default relative path resolves.

**`GEMINI_API_KEY not set in environment`** - Copy `.env.example` to `.env` and add your Gemini key, or export `GEMINI_API_KEY` before starting the app.

**Answer looks wrong** - Use the "This looks wrong — what should change?" correction form on the results page; your correction is appended as context and the query reruns.

**No chart appears** - The output planner judged the result better suited to text or a table, or there were no rows to plot. The figures are still shown in the table below.

## License

This project is licensed under the [MIT License](LICENSE).
