# NEXUSCHAT – Production Deployment Guide

## Architecture Overview
- **Frontend**: Netlify (static site, publish directory: `frontend`)
- **Backend**: Render (Web Service running Daphne ASGI for HTTP + WebSockets)
- **Database**: PostgreSQL (e.g., Neon or Render PostgreSQL) via `DATABASE_URL`
- **Channel Layer / WebSockets**: Redis (e.g., Upstash Redis with `rediss://` TLS) via `REDIS_URL`
- **Static Files**: WhiteNoise (`CompressedManifestStaticFilesStorage`)
- **Media Storage**: Persistent object storage (e.g., AWS S3 / Cloudflare R2 / Cloudinary) — Render's local disk is ephemeral across deploys.
- **WebRTC**: STUN + TURN (`WEBRTC_STUN_URL`, `WEBRTC_TURN_URL`, `WEBRTC_TURN_USERNAME`, `WEBRTC_TURN_CREDENTIAL`)

---

## 1. Database Setup (PostgreSQL / Neon)
1. Create a PostgreSQL database (e.g., on Neon).
2. Copy the connection string: `postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require`.
3. Note: Free tiers may sleep after inactivity; first request after sleep can take a few seconds.

## 2. Redis Setup (Upstash)
1. Create a Redis database on Upstash.
2. Copy the TLS Redis URL (`rediss://default:PASSWORD@HOST:PORT`).
3. Set `REDIS_URL` in Render environment variables.

## 3. Backend Deployment (Render)
1. Connect your GitHub repository to Render as a **Web Service**.
2. **Build Command**: `./backend/build.sh`
3. **Start Command**: `cd backend && daphne -b 0.0.0.0 -p $PORT config.asgi:application`
4. **Health Check Path**: `/api/health/`
5. **Environment Variables**:
   - `DEBUG=False`
   - `SECRET_KEY=<strong-random-secret>`
   - `ALLOWED_HOSTS=<your-render-domain>.onrender.com`
   - `DATABASE_URL=<postgres-url>`
   - `REDIS_URL=<upstash-rediss-url>`
   - `CORS_ALLOWED_ORIGINS=https://<your-netlify-site>.netlify.app`
   - `CSRF_TRUSTED_ORIGINS=https://<your-netlify-site>.netlify.app,https://<your-render-domain>.onrender.com`
   - `WEBRTC_STUN_URL=stun:stun.l.google.com:19302`
   - `WEBRTC_TURN_URL=<turn-url>`
   - `WEBRTC_TURN_USERNAME=<turn-username>`
   - `WEBRTC_TURN_CREDENTIAL=<turn-credential>`

## 4. Frontend Deployment (Netlify)
1. Update `frontend/config.js` production URLs to point to your Render backend:
   - `API_BASE_URL`: `https://<your-render-domain>.onrender.com/api`
   - `WS_BASE_URL`: `wss://<your-render-domain>.onrender.com/ws`
2. Connect your GitHub repository to Netlify:
   - **Base directory**: `frontend`
   - **Publish directory**: `.` (configured in `frontend/netlify.toml`)
   - **Build command**: *(leave empty)*

## 5. Post-Deployment Verification
1. Visit `https://<your-render-domain>.onrender.com/api/health/` and confirm `200 OK`.
2. Open your Netlify URL on desktop and mobile.
3. Register/login two accounts, test 1:1 messaging, block/unblock notifications, media upload, and voice/video calling.
