# NexusChat — Real-Time Glassmorphism Messaging Application

A full-stack, production-ready WhatsApp-inspired real-time messaging platform built with **Django**, **Django REST Framework**, **Django Channels (Daphne + Redis)**, **WebRTC**, and a **Glassmorphism HTML5/CSS3/Vanilla JS** frontend.

## Features

- **Authentication**: Registration (with avatar), Login (email or username), Logout, Password Reset, Token + Session auth.
- **Real-Time 1-to-1 & Group Messaging**: Instant WebSocket delivery, typing indicators, read receipts, reply previews, message editing/deletion, unread counters, archived/pinned/muted chats.
- **Media & Voice**: Image, video, audio, and document uploads with MIME/size validation, plus in-browser voice recording.
- **Status / Stories**: Text, image, and video statuses with configurable 24-hour expiration and viewer tracking.
- **WebRTC Voice & Video Calling**: Authenticated WebSocket signaling (`call.initiate`, `call.offer`, `call.answer`, `call.ice`, `call.end`), STUN support, and configurable TURN via environment variables.
- **Glassmorphism UI**: Purple/pink/blue gradients, frosted glass panels, light/dark theme toggle, and responsive mobile layout.

## Project Structure

```
├── .env.example
├── .gitignore
├── README.md
├── backend/
│   ├── build.sh
│   ├── Procfile
│   ├── requirements.txt
│   ├── manage.py
│   ├── config/          # settings, urls, asgi, wsgi
│   ├── core/            # shared base models
│   ├── accounts/        # custom User, auth, profile, user search
│   ├── contacts/        # contacts & blocked users
│   ├── chat/            # conversations, messages, WS consumers
│   ├── groups/          # group chat & admin/member management
│   ├── status_app/      # stories/status with expiration
│   ├── notifications/   # live & persistent notifications
│   └── calls/           # CallSession & WebRTC ICE config
└── frontend/
    ├── config.js        # API & WS URLs
    ├── netlify.toml     # Netlify static hosting config
    ├── auth.html        # Animated Glassmorphism login/register
    ├── index.html       # Main 3-column messaging app
    ├── css/
    └── js/
```

## Local Setup

1. **Backend**:
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # Linux/macOS: source .venv/bin/activate
   pip install -r backend/requirements.txt
   cd backend
   python manage.py migrate
   daphne -b 127.0.0.1 -p 8000 config.asgi:application
   ```
2. **Frontend**:
   Serve `frontend/` with any static server (e.g. `python -m http.server 8080 --directory frontend`) and open `http://localhost:8080/auth.html`.

## Testing

```bash
cd backend
python manage.py test
```

## Production Deployment

- **Frontend**: Deploy `frontend/` to **Netlify** (update `frontend/config.js` with your backend domain).
- **Backend**: Deploy `backend/` to **Render** or **Railway** (ASGI via `daphne -b 0.0.0.0 -p $PORT config.asgi:application`).
- **Database**: **Neon PostgreSQL** (`DATABASE_URL` with `sslmode=require`).
- **Redis**: **Upstash Redis** or **Redis Cloud** (`REDIS_URL`).
- **Media**: S3-compatible object storage (Cloudflare R2 / AWS S3) via `USE_S3_STORAGE=True`.

## Known Limitations

- **TURN Server**: WebRTC uses Google's public STUN server by default. Calls across strict symmetric NATs/firewalls require configuring `TURN_URL`, `TURN_USERNAME`, and `TURN_CREDENTIAL`.
- **Free Tier**: Free ASGI hosts may spin down after inactivity, causing initial WebSocket reconnect delays.
