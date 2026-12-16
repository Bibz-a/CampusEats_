Deploying Campus Eats with Render and Supabase

The app runs on Render. The database runs on Supabase. Both have free plans. This setup lives on the branch deploy/render-supabase.


Part 1: make the database on Supabase

1. Go to supabase.com and sign in with GitHub.
2. Click New project.
3. Name it campus-eats, type a database password and save it somewhere safe, and choose the region Southeast Asia (Singapore).
4. Wait about 2 minutes while the project is created.
5. Click Connect at the top of the project page.
6. Under Session pooler, copy the connection string. It looks like this:
   postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
7. Replace [YOUR-PASSWORD] with the password from step 3. Keep this string private.

Use the Session pooler string, not the Direct connection. Render can't reach the direct one.


Part 2: put the app on Render

1. Go to render.com and sign in with GitHub.
2. Click New, then Blueprint.
3. Pick the CampusEats_ repository and the branch deploy/render-supabase.
4. Render reads render.yaml and asks for DATABASE_URL. Paste the string from Part 1, step 7.
5. Click Apply. The first build takes about 5 minutes.
6. When it says Live, click the link at the top, ending in .onrender.com. That is your site.

The app creates its tables and loads the demo data on Supabase by itself on the first start.


Part 3: keep it awake

The free Render service sleeps after about 15 minutes with no visitors. A GitHub Action on the main branch (.github/workflows/keep-alive.yml) opens the site every 10 minutes so it stays awake. The home page also reads the database, so Supabase doesn't pause either.

1. On GitHub, open the CampusEats_ repository, then Settings.
2. Click Secrets and variables, then Actions, then the Variables tab.
3. Click New repository variable. Name: RENDER_URL. Value: your Render link, for example https://campus-eats.onrender.com (no slash at the end).
4. Open the Actions tab, click Keep Render awake, then Run workflow, to check it works. A green tick means the site answered.

GitHub allows at most one scheduled run every 5 minutes and sometimes starts them a few minutes late, so every 10 minutes is a safe choice. Running all month uses about 744 of Render's 750 free hours. To stop the pings, delete the RENDER_URL variable.


Signing in

Our live site: https://campus-eats-bbk4.onrender.com

The demo accounts get their password once, when the app first loads the demo data. On the first start that is the DEMO_PASSWORD shown under Environment on Render. Changing DEMO_PASSWORD later does not change the accounts; to use a new password, reset the data as described below. The emails are the same as in the README, for example admin@demo.local and student@giki.edu.pk.


Updating the site

Push to the deploy/render-supabase branch. Render rebuilds and restarts by itself. The data stays on Supabase.


Things to know

Without the Part 3 ping, the free Render service sleeps after about 15 minutes with no visitors, and the first visit after that takes up to a minute. Even with it, open the site once a few minutes before a demo.

The free Supabase project pauses after about a week with no activity. The ping prevents this, but if it happens, open it on supabase.com and click Restore.

Dish photos that vendors upload are saved on Render, not Supabase, and the free plan loses them when the app restarts. The photos that come with the app are not affected.

Four bundled dish photos carry stock-site watermarks. Replace them before sharing the link publicly.

To see the data, open Supabase, then Table Editor.

To start over with fresh demo data, or to change the demo password, run reset-demo from your own laptop against the Supabase database. This deletes every order, account and outlet on the live site. Render doesn't need a redeploy afterwards.

1. Open PowerShell in the project folder.
2. Point it at Supabase:
   $env:DATABASE_URL = "<the string from Part 1, step 7>"
3. Choose the password every demo account will use:
   $env:DEMO_PASSWORD = "<the password you want>"
4. Run:
   .venv\Scripts\flask --app wsgi reset-demo
   It asks you to confirm before deleting anything. Type y.
5. Optional: add two weeks of sample orders, complaints and reviews with the same password:
   .venv\Scripts\flask --app wsgi seed-sample
   (This command is on the main branch.)
6. Disconnect the terminal from Supabase, so later commands don't hit the live database by mistake:
   Remove-Item Env:DATABASE_URL


If the deploy fails

Open the campus-eats service on Render, then Logs, and look at the last red lines.

"password authentication failed": the password in DATABASE_URL is wrong. Reset the database password in Supabase (Project Settings, then Database) to letters and numbers only, put it in the string in place of [YOUR-PASSWORD] with no brackets, save it under Environment on Render, then Manual Deploy.
"Tenant or user not found": copy the Session pooler string again. The user must look like postgres.abcdxyz, not just postgres.
"Network is unreachable": you used the Direct connection. Use the Session pooler string (pooler.supabase.com, port 5432).
The site works but the demo password is refused: see Signing in above.
