const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);

window.NEXUS_CONFIG = {
    API_BASE_URL: isLocal
        ? "http://127.0.0.1:8000/api"
        : "https://YOUR-RENDER-SERVICE.onrender.com/api",

    WS_BASE_URL: isLocal
        ? "ws://127.0.0.1:8000/ws"
        : "wss://YOUR-RENDER-SERVICE.onrender.com/ws",
};