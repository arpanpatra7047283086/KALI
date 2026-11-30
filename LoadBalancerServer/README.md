# KALI AI Smart Load Balancer & Cache

This is a custom-built Load Balancer designed to distribute traffic across multiple KALI AI Backend instances. It provides high availability through **Smart Failover** and improves performance using **In-Memory Caching**.

## 🚀 How it Works

The Load Balancer acts as a "Gatekeeper" between your Frontend and your multiple Backend servers.

```mermaid
graph TD
    User((User/Frontend)) --> LB[Load Balancer Server]
    LB -- 1. Check Memory --> Cache{Cache?}
    Cache -- Yes --> User
    Cache -- No --> RR[Round Robin Selection]
    RR -- Try Server 1 --> B1[Backend 1]
    B1 -- Failed? --> B2[Backend 2]
    B2 -- Failed? --> B3[Backend 3]
    B3 -- Failed? --> B4[Backend 4]
    B1 -- Success --> User
    B2 -- Success --> User
    B3 -- Success --> User
    B4 -- Success --> User
```

### Key Features
1. **Routing**: Round robin distributes general requests; authenticated document requests use consistent per-user backend affinity.
2. **Smart Failover**: If a backend is down, the LB automatically tries the next one in the list. It only fails if **all** backends are unreachable.
3. **GET Caching**: The proxy cache policy is limited to unauthenticated `/health` GET requests. Document uploads bypass the cache.
4. **Document Uploads**: Multipart upload bodies are temporarily spooled to disk and streamed to the backend, keeping the complete file out of load-balancer RAM while preserving backend failover and per-user routing.
5. **Terminal Monitoring**: Real-time color-coded logs show exactly which backend is handling each request.

---

## 🛠 Management & Setup

### 1. Managing Backends
To add or remove backend servers, you only need to edit the `.env` file. No code changes required.

1. Open `.env` (Create it if missing).
2. Update the `BACKEND_URLS` variable:
   ```env
   # Format: URL1,URL2,URL3... (Separated by commas, no spaces)
   BACKEND_URLS=https://backend1.com,https://backend2.com,https://backend3.com
   ```
3. **Restart the server** for changes to take effect.

For Render, set `BACKEND_URLS` in the **Load Balancer web service's**
Environment settings and redeploy. A local `LoadBalancerServer/.env` file is
gitignored and is not uploaded with the deployment. The localhost fallback is
available for local development only; on Render the service fails at startup
if `BACKEND_URLS` is missing or points to localhost.

Every backend in `BACKEND_URLS` must run the same application version and use
the same `MONGODB_URI`, `MONGODB_DATABASE`, and `JWT_SECRET_KEY`. If backends
use separate databases, a document or chat session can return 404 on one
backend and succeed on another. The backend `/api/health` endpoint confirms
that a service is up; it does not verify that its data is shared.

Authenticated document API requests are routed to a consistent backend based
on the access token's user subject, so uploads and their status/list requests
stay together across token refreshes. If that backend is unavailable, normal
failover still applies. Document ingestion runs as a backend background task
after the upload response; logging out or navigating away does not cancel it.
The documents API persists processing progress for later status checks.
Each load-balancer request log includes a short request ID so concurrent
requests and any retries can be distinguished in Render logs.

### 2. Configuration Options
| Variable | Description | Default |
| :--- | :--- | :--- |
| `BACKEND_URLS` | List of your backend Render/Local URLs | `http://localhost:8000` |
| `CACHE_TTL` | How many seconds to keep a response in memory | `60` |

---

## 💻 Running Locally

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the server:
   ```bash
   uvicorn main:app --reload
   ```

### Monitoring the Terminal
Watch for these status codes in your terminal:
- `[ROUTE]`: The LB is picking a server.
- `[OK]`: Request successful.
- `[FAIL]`: A server is down.
- `[FAILOVER]`: Switching to the next server automatically.

---

## 🌐 Deployment (Render)

1. Create a **Web Service** on Render.
2. Set **Root Directory** to `LoadBalancerServer`.
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add `BACKEND_URLS` to the **Environment Variables** tab.

**Important:** Update your Frontend `.env` to point to this Load Balancer URL instead of a single backend link.
