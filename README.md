Campus Eats - GIKI Group 4 campus food ordering and delivery system

How to run it on your computer. Pick option A or option B.


Option A: with Docker (easiest)

1. Install Docker Desktop and open it.
2. Download this project and open a terminal in its folder.
3. Copy the file .env.example and name the copy .env
4. Open .env and change SECRET_KEY and POSTGRES_PASSWORD to any long random text. Set DEMO_PASSWORD=demo1234
5. Run: docker compose up --build
6. Wait until it says it is listening, then open http://localhost:5000 in your browser.
7. To stop it, press Ctrl+C, then run: docker compose down


Option B: with Python only

1. Install Python 3.12 or newer.
2. Download this project and open a terminal in its folder.
3. Run: python -m venv .venv
4. Run: .venv\Scripts\pip install -r requirements.txt
5. Run: .venv\Scripts\flask --app wsgi init-db
6. Run: .venv\Scripts\flask --app wsgi seed-demo
7. Run: .venv\Scripts\python run.py
8. Open http://localhost:5000 in your browser.
9. To stop it, press Ctrl+C. Next time, only step 7 is needed.

This uses a simple local database file. To use PostgreSQL instead, set DATABASE_URL before step 5, for example:
$env:DATABASE_URL = "postgresql://postgres:yourpassword@localhost:5432/campus_food"


Signing in

Every demo account uses the password demo1234

Administrator: admin@demo.local
Vendor: vendor.raju@demo.local (also vendor.ayaan, vendor.hotspicy, vendor.gikcafe)
Rider: rider.hotspicy@demo.local (also rider.raju)
Student: student@giki.edu.pk

To start over with fresh demo data, run: .venv\Scripts\flask --app wsgi reset-demo


Opening it on a phone

Both devices must be on the same Wi-Fi. Option A already allows this. For option B, run $env:HOST = "0.0.0.0" before step 7. Then open http://<your laptop's IP>:5000 on the phone, and allow port 5000 through Windows Firewall if asked.


Running the tests

Run: .venv\Scripts\pip install pytest
Run: .venv\Scripts\python -m pytest


If something goes wrong

"relation does not exist": run the init-db command again.
Can't sign in: check the password, or reset the demo data.
Port 5000 already in use: close the other program using it, or set $env:PORT = "5001" and open localhost:5001.


SEM 5 Software Engineering project by Labiba Ahmad, Maimoona Saboor and Qurat ul Ain Ahmed. Demo menus and prices are sample data. Some dish photos come from stock sites and carry watermarks; replace them before making the site public.
