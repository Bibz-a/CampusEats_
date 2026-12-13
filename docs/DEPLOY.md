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


Signing in

Open the campus-eats service on Render, then Environment. DEMO_PASSWORD shows the password for every demo account. The emails are the same as in the README, for example admin@demo.local and student@giki.edu.pk.


Updating the site

Push to the deploy/render-supabase branch. Render rebuilds and restarts by itself. The data stays on Supabase.


Things to know

The free Render service sleeps after about 15 minutes with no visitors. The first visit after that takes up to a minute, so open the site a few minutes before a demo.

The free Supabase project pauses after about a week with no activity. If that happens, open it on supabase.com and click Restore.

Dish photos that vendors upload are saved on Render, not Supabase, and the free plan loses them when the app restarts. The photos that come with the app are not affected.

Four bundled dish photos carry stock-site watermarks. Replace them before sharing the link publicly.

To see the data, open Supabase, then Table Editor.

To start over with fresh demo data, run reset-demo from your own laptop against the Supabase database. This deletes every order, account and outlet on the live site.

1. Open a terminal in the project folder.
2. Point it at Supabase:
   $env:DATABASE_URL = "<the string from Part 1, step 7>"
3. Use the same demo password as Render:
   $env:DEMO_PASSWORD = "<DEMO_PASSWORD from Render>"
4. Run:
   .venv\Scripts\flask --app wsgi reset-demo
   It asks you to confirm before deleting anything.
5. Close the terminal afterwards, so later commands don't hit the live database by mistake.
