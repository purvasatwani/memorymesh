# Deployment (nothing here has been executed for you: it needs your accounts)

Two supported layouts. **A is simplest and recommended for the hackathon.**

## A. One service on Render (API + UI) + Neon Postgres
1. **Neon**: create a project → copy the connection string (`postgresql://user:pass@host/db?sslmode=require`).
2. Push this repo to GitHub (`git init && git add . && git commit -m "MemoryMesh X" && git remote add origin … && git push -u origin main`).
3. **Render** → New → Blueprint → select the repo (reads `render.yaml`). Set `DATABASE_URL` to the Neon string. `JWT_SECRET` is auto-generated.
   Set `CORS_ORIGINS` to your Render URL (e.g. `https://memorymesh-x.onrender.com`). The Docker image runs `alembic upgrade head` on every start.
4. Open `https://<service>.onrender.com` → click **Try the demo**.
   (Render free tier sleeps after inactivity: open the URL once before judging; first load can take ~1 min.)

## B. UI on Vercel, API on Render
1. Do steps 1–3 above but set `SERVE_FRONTEND=false` (optional) and `CORS_ORIGINS=https://<your-app>.vercel.app`.
2. **Vercel** → Import repo → Root Directory `frontend` → add env `VITE_API_URL=https://<service>.onrender.com` → Deploy (`vercel.json` handles SPA routing).
3. After the first Vercel deploy, put the final URL into Render's `CORS_ORIGINS` and redeploy.

## Checklist (tick only after you have seen it work)
- [ ] `GET https://<api>/api/health` → `{"status":"ok"}`
- [ ] `GET https://<api>/api/health/db` → `{"status":"ok","database":"postgresql"}`
- [ ] Frontend loads over HTTPS and shows the login page; no request goes to `localhost` (browser devtools → Network)
- [ ] Register a new org; sign out/in works (auth)
- [ ] Add information: `Server A uses Python 3.10.` then `Server A was migrated to Python 3.12.` → REPLACE (memory insertion + conflict handling)
- [ ] Time Machine on a date before the migration shows 3.10 (historical retrieval)
- [ ] Knowledge Graph renders; Try the demo → Run all scenarios → all "behaved as expected"
- [ ] `/api/docs` loads; Evaluation page shows the report
- [ ] `JWT_SECRET` is not the default (the app refuses to start in production otherwise)

Troubleshooting: CORS error → `CORS_ORIGINS` must contain the exact origin (no trailing slash); 500 on start → check `DATABASE_URL`/`sslmode=require`; blank page on refresh at a deep link on Vercel → `vercel.json` rewrite missing.
