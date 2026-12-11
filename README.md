# Campus Eats: Centralized Campus Food Ordering and Delivery System

Release 1.0 of the GIKI Group 4 project, built to `SRS_Group4_v1.1`. Students order from campus outlets for pickup or delivery and pay cash. Vendors manage menus and orders, riders deliver, and administrators manage outlets, accounts and complaints.

Stack (SRS 2.4): Python, Flask, Flask-Login, Flask-SQLAlchemy, Flask-SocketIO (with 10-second polling fallback), PostgreSQL 16+, Jinja2, Bootstrap 5.

## Run with Docker (recommended)

Prerequisites: Docker Desktop.

```powershell
Copy-Item .env.example .env   # then edit SECRET_KEY and POSTGRES_PASSWORD
docker compose up --build
```

Open http://localhost:5000. Other devices on the campus network use `http://<laptop-ip>:5000`.

`docker compose down` stops it; add `-v` to also delete the database.

## Run without Docker

Prerequisites: Python 3.12+, PostgreSQL 16+.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
createdb -U postgres campus_food
$env:DATABASE_URL = "postgresql://postgres:<password>@localhost:5432/campus_food"
$env:SECRET_KEY = "<long random string>"
.venv\Scripts\flask --app wsgi init-db
.venv\Scripts\flask --app wsgi seed-demo
.venv\Scripts\python run.py
```

Set `HOST=0.0.0.0` to let other devices on the network connect. Without `DATABASE_URL` the app falls back to a local SQLite file, which is for quick trials only.

## Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | SQLite file in `instance/` |
| `SECRET_KEY` | Signs session cookies. Use a long random value; if missing or a placeholder, a random key is created and kept in `instance/secret_key` | generated |
| `SEED_DEMO` | `1` loads demo data on an empty database (Docker only) | `0` |
| `DEMO_PASSWORD` | Password for the demo accounts | `demo1234` locally; in Docker a random one is generated and printed to the log |
| `SESSION_COOKIE_SECURE` | `1` when served over HTTPS | `0` |
| `TRUST_PROXY` | `1` behind a hosting proxy (Render) | `0` |
| `APP_TIMEZONE` | Campus time zone for opening hours | `Asia/Karachi` |
| `STUDENT_EMAIL_DOMAIN` | Required student email domain | `giki.edu.pk` |
| `LOG_DIR` | Where `app.log` is written | `logs/` |

## Demo accounts

Created by `seed-demo`. Password: `DEMO_PASSWORD` (`demo1234` when running locally without Docker; Docker generates one and prints it in `docker compose logs web` if you leave it empty).

| Role | Email |
|---|---|
| Administrator | admin@demo.local |
| Vendor, Raju Restaurant | vendor.raju@demo.local |
| Vendor, Ayaan Gardens | vendor.ayaan@demo.local |
| Vendor, Hot & Spicy | vendor.hotspicy@demo.local |
| Vendor, GIKCafe | vendor.gikcafe@demo.local |
| Rider, Hot & Spicy | rider.hotspicy@demo.local |
| Rider, Raju Restaurant | rider.raju@demo.local |
| Student | student@giki.edu.pk |

Demo menus and prices are sample data. Confirm real menus and prices with each outlet before going live (SRS 6.3, TBD-12).

To create a real administrator: `flask --app wsgi create-admin --email you@example.com`.

## Hosting from GitHub

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Bibz-a/CampusEats_?quickstart=1)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Bibz-a/CampusEats_)

**Codespaces (runs on GitHub, under your account):** click the first button, then **Create codespace**. The app installs and starts by itself (about 2 minutes) and opens at `https://<codespace-name>-5000.app.github.dev`. The terminal prints the demo password. The link only works for your GitHub account until you set port 5000 to **Public** in the Ports tab. A codespace stops after 30 idle minutes and uses your free Codespaces hours; restart it from github.com/codespaces.

**Render (always-on public link):** click the second button. It uses `render.yaml` and is described below.

GitHub Pages only serves static files, so it cannot run this app. The repository instead:

1. Runs the tests on SQLite and PostgreSQL 16 on every push (`.github/workflows/ci.yml`).
2. Builds the Docker image, starts it with `docker compose`, checks it responds, and on `main` pushes it to `ghcr.io/<owner>/<repo>`.
3. Includes `render.yaml`, so Render can deploy straight from the repository:
   Render dashboard → New → Blueprint → pick this repository → Apply.
   Render creates the PostgreSQL database and generates `SECRET_KEY` and `DEMO_PASSWORD` (shown under the service's Environment tab).

Free-tier limits to know before a demo:

- The free web service sleeps after about 15 minutes without visitors; the first visit after that takes up to a minute.
- The free PostgreSQL database expires after 30 days. Create a new one (or upgrade) before then.
- Free services have no persistent disk, so photos vendors upload are lost when the service redeploys or restarts. The bundled dish photos are unaffected. For lasting uploads, use a paid plan with a disk mounted at `/app/instance/uploads`.
- Four bundled photos carry stock-site watermarks (see Credits). Replace them before sharing the link publicly.

Hosted deployment is described in SRS v1.2, Sections 2.4 and 7.10.

## Tests

```powershell
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest
```

Set `TEST_DATABASE_URL` to run the same tests against an empty PostgreSQL database.

The suite covers the order lifecycle, every business rule (BR-01 to BR-14), role and outlet access (every URL is checked for every role), input validation, idempotent ordering, complaints and refunds, ratings, offers and error logging.

## Code layout

One blueprint per module (NFR-MNT-01):

| Module | Folder |
|---|---|
| Auth | `app/auth` |
| Marketplace | `app/marketplace` |
| Ordering | `app/ordering` |
| Vendor | `app/vendor` |
| Delivery | `app/delivery` |
| Complaints | `app/complaints` |
| Admin | `app/admin` |
| Reviews & Offers | `app/reviews` |
| Order rules and state machine | `app/services/orders.py` |
| Notifications (SocketIO) | `app/services/notify.py` |
| Data model (SRS 7.4) | `app/models.py` |

## Quick guides

**Students:** register with your GIKI email, pick an outlet, add items (add a note for preparation), then check out. Choose pickup or delivery, now or later today, and confirm cash payment. Follow the order under My orders. You can cancel while it is Pending. Report a problem within 24 hours of the order finishing.

**Vendors:** new orders appear on Orders with a sound. Accept them with a preparation time, or reject them with a reason. Then mark Preparing, then Ready. For delivery orders, assign an Available rider, or switch the order to pickup if none is free. Manage items on Menu, and hours and pausing on Hours. Respond to complaints and mark cash refunds paid.

**Riders:** set yourself Available, then accept or decline requests. Mark Picked up, On my way, Arrived, and finally Handed over and paid. If the student can't be reached after 10 minutes and two calls, report a failed delivery.

**Administrators:** add outlets, then create vendor and rider accounts linked to them. Deactivate accounts when needed, filter orders, decide complaints (refund as cash or outlet credit), and hide abusive reviews.

## Troubleshooting

- **Can't sign in:** the account may be deactivated. Ask the administrator. Sessions end after 60 minutes idle.
- **Other phones can't reach the app:** run with `HOST=0.0.0.0` (Docker already does), use the laptop's campus IP, and allow port 5000 through Windows Firewall.
- **Status doesn't update:** pages poll every 10 seconds even without SocketIO. Check that the device is still on the campus network, then refresh.
- **`relation does not exist`:** run `flask --app wsgi init-db`.

## Credits

SEM 5 Project, Software Engineering: Labiba Ahmad, Maimoona Saboor, Qurat ul Ain Ahmed.

Food photos supplied by the team (originals in `images/`, resized copies in `app/static/img/`).

Some photos are from stock or recipe sites and still carry their marks: Chicken Club Sandwich and Chicken Tikka (Vecteezy watermark), Chicken Corn Soup and Daal Chawal (photographer credit). Check each photo's licence, or replace it, before the site is public.

Vendors can upload, replace or remove a dish photo from **Menu → Edit** (JPG, PNG or WebP, up to 8 MB). Uploads are re-saved as clean 720 × 720 JPEGs in `UPLOAD_DIR` (default `instance/uploads`; the `uploads` volume in Docker), so they survive rebuilds. `sync-photos` never replaces a vendor's upload.

To use new photos: put them in `images/`, add them to `PLAN` in `tools/prepare_photos.py` and run `python tools/prepare_photos.py images app/static/img/food` (needs Pillow), add the dish name to `PHOTOS` in `app/cli.py`, then run `flask --app wsgi sync-photos`.
Bootstrap 5 (MIT), Archivo and Space Mono fonts (SIL Open Font License), Socket.IO client (MIT), Flask and its extensions (BSD).
