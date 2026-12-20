Campus Eats - GIKI Group 4 campus food ordering and delivery system

Live demo: https://campus-eats-bbk4.onrender.com (ask the team for the demo password)

How the project is laid out

backend/     the Python (Flask) server
  app/         one folder per feature (auth, marketplace, ordering, vendor, delivery, complaints, reviews, admin)
  app/services/  the order rules, shared by every role
  app/models.py  the database tables
  tests/       the automatic tests (pytest)
  tools/       the speed test and the photo resizer
  config.py, run.py (local server), wsgi.py (server in Docker), requirements.txt
frontend/    what the browser gets
  templates/   the HTML pages (Jinja)
  static/      CSS, JavaScript and dish photos
  photo_sources/  the original dish photos, before resizing
docs/        SRS checklist and test results
docker/, Dockerfile, docker-compose.yml, render.yaml   running it in Docker and on Render
start_demo.ps1   starts the PostgreSQL demo on Windows

Run every command below from the project folder (the one with this README), not from inside backend/.


How to run it on your computer. Pick option A, B or C.


Option A: with Docker

1. Install Docker Desktop and open it.
2. Download this project and open a terminal in its folder.
3. Copy the file .env.example and name the copy .env
4. Open .env and change SECRET_KEY and POSTGRES_PASSWORD to any long random text. Set DEMO_PASSWORD=demo1234
5. Run: docker compose up --build
6. Wait until it says it is listening, then open http://localhost:5000 in your browser.
7. To stop it, press Ctrl+C, then run: docker compose down


Option B: with Python only (no database to install)

1. Install Python 3.12 or newer.
2. Download this project and open a terminal in its folder.
3. Run: python -m venv .venv
4. Run: .venv\Scripts\pip install -r backend\requirements.txt
5. Run: .venv\Scripts\flask --app backend/wsgi init-db
6. Run: .venv\Scripts\flask --app backend/wsgi seed-demo
7. Run: .venv\Scripts\python backend\run.py
8. Open http://localhost:5000 in your browser.
9. To stop it, press Ctrl+C. Next time, only step 7 is needed.

This keeps the data in a local file (instance/campus_food.db).


Option C: with PostgreSQL (what we use for the demo)

1. Install Python 3.12 or newer and PostgreSQL 16 or newer.
2. In pgAdmin, create an empty database called campus_food.
3. Do steps 2 to 4 of option B.
4. Run: .\start_demo.ps1 -Reset
   It asks for your PostgreSQL password, loads the demo data and sample orders, and starts the site.
5. Open http://localhost:5000 in your browser.
6. Next time, run .\start_demo.ps1 without -Reset to keep the data that is already there.

If Windows blocks the script, run this once first: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned


Signing in

Every demo account uses the password demo1234 on your computer.

Administrator: admin@demo.local
Vendors: vendor.raju@demo.local, vendor.ayaan@demo.local, vendor.hotspicy@demo.local, vendor.gikcafe@demo.local
Riders: rider.hotspicy@demo.local, rider.raju@demo.local
Student: student@giki.edu.pk

With the sample data (option C, or the seed-sample command below) there are also:
Students: u2024101@giki.edu.pk to u2024110@giki.edu.pk
Riders: rider.ayaan@demo.local, rider.gikcafe@demo.local, rider2.raju@demo.local


Demo data commands

Load sample orders, complaints, refunds and reviews: .venv\Scripts\flask --app backend/wsgi seed-sample
It adds 10 students, 3 riders, 52 orders, 6 complaints, 2 refunds and 19 reviews. Running it again adds nothing.

Start over with fresh demo data: .venv\Scripts\flask --app backend/wsgi reset-demo
This deletes everything in the database the terminal points at.


Opening it on a phone

Both devices must be on the same Wi-Fi. Option A already allows this. For options B and C, run $env:HOST = "0.0.0.0" before starting. Then open http://<your laptop's IP>:5000 on the phone, and allow port 5000 through Windows Firewall if asked.


The hosted version

The live demo runs on Render, with the database on Supabase. Both are free plans. The setup is on the branch deploy/render-supabase; the steps are in docs/DEPLOY.md on that branch.
A GitHub Action (Keep Render awake) opens the site every 10 minutes so it doesn't fall asleep. It needs the repository variable RENDER_URL.


Running the tests

Run: .venv\Scripts\pip install pytest
Run: .venv\Scripts\python -m pytest
All 87 tests should pass. GitHub runs them again on every push.

Speed test (NFR-PERF-01 and 02), with the app running: .venv\Scripts\python backend\tools\speed_test.py http://127.0.0.1:5000

Every run saves its output in the test_results folder:
- pytest_latest.txt: the last pytest run, with every test's name, result and time
- speed_latest.txt: the last speed test run
- history.log: one line for every run, newest at the bottom


If something goes wrong

"relation does not exist": run the init-db command again.
Can't sign in: check the password. After 5 wrong tries, sign-in is locked for 15 minutes. If the password is wrong everywhere, run reset-demo.
Signed out by itself: sessions end after 60 minutes without use.
Port 5000 already in use: close the other program using it, or set $env:PORT = "5001" and open localhost:5001.
start_demo.ps1 says it can't connect: check the password, and that PostgreSQL is running and has a database called campus_food.
The hosted site is slow to open: it may have been asleep. Wait up to a minute and reload.


SEM 5 Software Engineering project by Labiba Ahmad, Maimoona Saboor and Qurat ul Ain Ahmed. Demo menus and prices are sample data. Some dish photos come from stock sites and carry watermarks; replace them before making the site public.
