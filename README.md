# CampusFinder: AI Lost & Found with PostgreSQL + pgvector

Advanced DBMS final project. Students report lost and found items with a photo and a description. OpenAI **CLIP**
turns both into 512-dimension vectors that are stored in **PostgreSQL with the pgvector extension** (the vector database).
A database **trigger** compares every new item with the open items of the opposite type and creates matches and notifications automatically.

## 1. Purpose and key features
* Photo and text similarity search ("black wallet" finds a photo of a dark leather purse), CLIP image and text vectors in one space.
* Automatic match notifications (trigger), calibrated 0 to 100 percent match score with a tunable threshold.
* Claim workflow with row locking so two people can never claim the same item, admin review (approve / reject).
* Student and Admin dashboards, charts, audit log, light and dark theme, validation and pop-up notifications everywhere.
* Database insights page: live `EXPLAIN ANALYZE` of the vector query (HNSW index vs sequential scan), index list, settings, maintenance jobs.

## 2. Tech stack
| Layer | Technology |
|---|---|
| Database | PostgreSQL 16 + **pgvector** (HNSW indexes, cosine distance `<=>`) |
| AI model | CLIP `clip-ViT-B-32` through sentence-transformers (text and image, 512 dimensions) |
| Backend | Python 3.10 to 3.12, FastAPI, psycopg 3 (connection pool), bcrypt |
| Frontend | Jinja2 templates, hand-written CSS (light/dark), vanilla JavaScript, Chart.js (bundled locally) |
| Run | Docker Compose for the database, `python run.py` for the app |

## 3. How to run on your laptop (Windows / macOS / Linux)
**Install once:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (start it and wait until it says "running"),
[Python 3.11 or 3.12](https://www.python.org/downloads/) (on Windows tick "Add Python to PATH"), and optionally VS Code.

```bash
# 1. Open the project folder in VS Code, then open a terminal (Terminal > New Terminal)

# 2. Start the database (PostgreSQL + pgvector in Docker)
docker compose up -d

# 3. Create a virtual environment
python -m venv venv
venv\Scripts\activate            # Windows (PowerShell / CMD)
# source venv/bin/activate       # macOS / Linux

# 4. Install packages. On Windows/Linux install the smaller CPU build of PyTorch first (recommended):
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# 5. Create the settings file
copy .env.example .env           # Windows   (macOS/Linux: cp .env.example .env)

# 6. (Optional) add demo students and reports so dashboards are not empty
python scripts/seed_demo.py

# 7. Start the app
python run.py
```
Open **http://127.0.0.1:8000**. The first start downloads the CLIP model (about 600 MB, one time only) so give it a few minutes;
the terminal shows "CampusFinder is ready" when it is done. All tables, indexes, functions, triggers and views are created automatically.

**Logins**
| Role | Email | Password |
|---|---|---|
| Admin (security office) | admin@campus.edu | Admin@12345 |
| Demo students (after step 6) | ayesha@campus.edu, bilal@campus.edu, hamza@campus.edu | Student@123 |
| New students | use the Register page | |

**Stop / restart:** press `Ctrl + C` in the terminal; `docker compose stop` stops the database (data is kept in a Docker volume).
Next time just run `docker compose up -d`, activate the venv and run `python run.py`.

### Troubleshooting
| Problem | Fix |
|---|---|
| `Could not connect to PostgreSQL` | Docker Desktop is not running, or run `docker compose up -d` again. |
| `port is already allocated` (5433 or 8000) | Change the port in `docker-compose.yml` / `.env` (keep `DATABASE_URL` in sync). |
| `pip` fails on torch | Run the CPU torch command from step 4 first. Use Python 3.11 or 3.12. |
| Model download is slow or blocked | Needs internet once. It is cached afterwards in `~/.cache/huggingface`. |
| Want a clean database | `docker compose down -v` then `docker compose up -d` (this deletes all data). |

## 4. How the vector database is used
1. `EmbeddingService` (CLIP) converts the description text (and the photo) into `vector(512)` values.
2. `items.desc_embedding` and `items.image_embedding` store them in PostgreSQL (`CREATE EXTENSION vector`).
3. **HNSW indexes** (`vector_cosine_ops`, partial on `status = 'open'`) make nearest-neighbour search fast.
4. `fn_hybrid_search()` = SQL filters (type, category, location, date) + vector similarity: stage 1 fetches nearest candidates with
   `ORDER BY embedding <=> query LIMIT n` (uses the index), stage 2 re-ranks them with calibrated scores.
5. Trigger `trg_items_match` calls `fn_match_item()`, which scores the new item against opposite open items with `fn_pair_score()`
   (photo to photo, text to text, photo to text) and stores matches above the threshold.
6. Cosine similarity = `1 - (a <=> b)`. CLIP similarities differ by modality, so they are rescaled to 0 to 100 percent
   (settings are editable under Admin > Database insights).

## 5. Lecture topics and where they are used
| Week | Topic | Where |
|---|---|---|
| 2 | Keys, constraints, 3NF, joins, views, indexes, EXPLAIN | `01_schema.sql`, `02_indexes.sql`, `06_views.sql`, Insights page |
| 3 | Stored procedures, PL/pgSQL, IN/OUT parameters, control flow | `04_procedures.sql` (`sp_report_item`, `sp_file_claim`, `sp_approve_claim`, ...) |
| 4 | Functions, triggers (BEFORE/AFTER, OLD/NEW), audit | `03_functions.sql`, `05_triggers.sql` |
| 5 | Cursors, dynamic SQL, materialized views | `sp_expire_old_items`, `sp_rematch_all`, `fn_dynamic_report`, `mv_daily_stats` |
| 6 | Transactions, ACID, rollback, isolation | every procedure call is one transaction, `db/demos/03_isolation_demo.sql` |
| 7 | Locking, deadlock, MVCC, `SELECT FOR UPDATE` | `sp_file_claim`, `db/demos/01` and `02` |
| 8 | Backup, WAL, recovery | `db/backup/`, `db/demos/05_pitr_steps.md` |
| 11 | Flexible schema (NoSQL idea inside SQL) | `items.attributes JSONB` (colour, brand) |
| 12 | Data warehouse, ETL, star schema | `08_warehouse.sql`, `sp_run_etl`, Analytics page |
| 9, 10 | Distribution, replication | Not implemented in code (single-node project). Explain as future work: read replicas for search. |

## 6. Project structure
```
campus-lost-found/
├── docker-compose.yml        PostgreSQL + pgvector container
├── requirements.txt, .env.example, run.py
├── db/
│   ├── init/                 01 schema, 02 indexes, 03 functions, 04 procedures, 05 triggers, 06 views, 07 seed, 08 warehouse
│   ├── demos/                MVCC, deadlock, isolation, EXPLAIN, PITR steps (for the viva)
│   └── backup/               backup and restore scripts
├── app/
│   ├── main.py, config.py, database.py, deps.py, web.py
│   ├── services/             Embedding, Auth, Item, Search, Claim, Notification, Admin services (classes)
│   ├── routers/              auth.py, student.py, admin.py
│   ├── templates/            auth/, student/, admin/, partials/
│   └── static/               css, js, fonts, vendor (Chart.js), uploads
├── scripts/                  seed_demo.py, benchmark_search.py
└── tests/test_app.py         end-to-end test (85 checks)
```

## 7. Security and validation
bcrypt password hashing, strong password rules, login lockout after 5 failures (15 minutes), generic login error messages,
CSRF tokens on every POST, session fixation protection, role checks on every route, upload validation (real image, size, type),
parameterised SQL only, whitelisted dynamic SQL, duplicate-claim protection, validation on both the browser and the server (and again in the database).

## 8. Run the automated test (optional)
`set EMBEDDING_BACKEND=fake` (Windows) or `export EMBEDDING_BACKEND=fake`, then `python tests/test_app.py` (needs a PostgreSQL with pgvector on port 5432
and user/password postgres; edit `DATABASE_URL` inside the test if yours differs). The fake embedder is used **only** for tests; the app uses CLIP.
