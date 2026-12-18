# Pub/Sub Messaging System (FastAPI + uv + Vue 3 + TypeScript)

Sistema completo de mensageria assíncrona **Publish-Subscribe (Pub/Sub)** inspirado no Google Cloud Pub/Sub, com broker em **Python + uv + FastAPI** e painel interativo em **Vue 3 + TypeScript** (tema claro e escuro).

## Visão Visual do Sistema

### Tópicos & Publisher (Tema Claro)
![Tópicos e Publisher](docs/screenshots/02-publisher-light.png)

### Assinaturas, Pull Worker & Push Idempotente (Tema Escuro)
![Assinaturas e Workers em Dark Mode](docs/screenshots/03-subscriptions-dark.png)

### Dead-Letter Topic (DLQ) & Auditoria do Broker
![DLQ e Auditoria](docs/screenshots/04-dlq-audit-dark.png)

### Observabilidade (Métricas Prometheus em Tempo Real)
![Painel de Observabilidade](docs/screenshots/05-observability-light.png)

<details>
<summary>Ver Tela de Login Protegida</summary>

![Tela de Login](docs/screenshots/01-login.png)

</details>

---

## Conceitos e Recursos Implementados

- **Publisher**: Publica eventos (`json`, `text` ou `binary` Base64 + `attributes` + `ordering_key`) em um tópico e recebe imediatamente o `message_id`, com **Visão de Código** em tempo real (`cURL`, `Python`, `TypeScript`).
- **Topic**: Canal nomeado que recebe mensagens, exibe as assinaturas vinculadas e executa **Fan-out** independente para cada assinatura compatível.
- **Subscription (Pull & Push)**:
  - **Pull**: Consumo sob demanda (`POST /api/subscriptions/{name}/pull`) com controle de `max_messages` e `ack_deadline_seconds`.
  - **Push**: Entrega automática via `HTTP POST` pelo broker, com **proteção anti-SSRF** (bloqueio de hosts de metadata) e assinatura **HMAC-SHA256** (`X-PubSub-Signature`).
- **ACK / NACK, Ack Deadline & Backoff Exponencial**:
  - `ACK` confirma e remove a mensagem da assinatura.
  - `NACK` ou expiração de `ack_deadline_seconds` agenda retry com **backoff exponencial + jitter** (`retry_backoff_seconds`).
- **At-least-once & Idempotência**: Subscribers de demonstração mantêm ledger por `message_id`, ignorando entregas duplicadas sem repetir efeitos colaterais.
- **Dead-Letter Topic (DLQ)**: Redirecionamento automático ao atingir `max_delivery_attempts`, com painel para **inspeção em modal**, **Replay** (individual ou em lote), **Descarte** auditado em `audit_events` e **Exportação em JSON / CSV**.
- **Ordering Key**: Entrega sequencial FIFO por `ordering_key` dentro da assinatura.
- **Filtro por Atributos**: Assinaturas podem definir `filter_attributes` (ex.: `{"tier": "vip"}`) para receber apenas mensagens compatíveis.
- **Tempo Real (SSE) & Observabilidade**:
  - `GET /api/events/stream` atualiza o frontend instantaneamente via Server-Sent Events.
  - `GET /metrics` e `GET /api/metrics` expõem métricas no formato **Prometheus** (tópicos, assinaturas, mensagens publicadas/armazenadas, DLQ, entregas por status e histograma de latência Push).
- **Banco Dual (SQLite / PostgreSQL)**: Suporta SQLite por padrão e PostgreSQL via `DATABASE_URL`.
- **Autenticação & RBAC**:
  - Usuário administrador inicial (`admin` / `admin123`) criado automaticamente no primeiro boot, protegendo todas as rotas `/api/*`.
  - **Usuários** (`username` + `password` → `POST /api/auth/login`), **Clients M2M** (`client_id` + `client_secret` → `POST /api/auth/token`) e **API Key** (`PUBSUB_API_KEY`).
  - **Construtor visual de escopos** por tópico e assinatura (`admin`, `topic:publish:<t>`, `topic:read:<t>`, `topic:write:<t>`, `sub:consume:<s>`, `sub:write:<s>`, `dlq:manage:*`).

---

## Como Executar

### 1. Backend (`backend/`)

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload
```

O servidor sobe em `http://127.0.0.1:8000` (Swagger UI em `http://127.0.0.1:8000/docs`, métricas Prometheus em `http://127.0.0.1:8000/metrics`).

#### Usando PostgreSQL (opcional)

```powershell
cd backend
uv sync --extra postgres
$env:DATABASE_URL = "postgresql://usuario:senha@localhost:5432/pubsub"
uv run uvicorn app.main:app --reload
```

Variáveis de ambiente suportadas:
- `DATABASE_URL`: `sqlite:///pubsub.db` (padrão) ou `postgresql://user:pass@host:5432/db`.
- `PUBSUB_ADMIN_USER` / `PUBSUB_ADMIN_PASSWORD`: credenciais do usuário admin inicial (padrão `admin` / `admin123`).
- `PUBSUB_API_KEY`: chave mestre opcional aceita via `X-API-Key` ou `Authorization: Bearer`.
- `PUBSUB_TOKEN_SECRET`: segredo persistente recomendado em produção para assinar os Bearer tokens de `/api/auth/login` e `/api/auth/token`.
- `PUBSUB_PUSH_SIGNING_SECRET`: segredo HMAC global fallback para entregas Push caso a assinatura não defina `signing_secret`.

### 2. Frontend (`frontend/`)

```powershell
cd frontend
npm install
npm run dev
```

Acesse `http://localhost:5173`, faça login com `admin` / `admin123` e clique em **Seed Cenário Demo** no Hero para criar o fluxo `pedido-criado` → `estoque` (Pull), `notificacoes` (Push), `faturamento` (Push + DLQ) e `pedido-dlq`.

---

## Exemplos de Uso (API)

### 1. Obter Bearer Token (Login ou Client Credentials)

```bash
# Via Usuário e Senha
curl -X POST "http://127.0.0.1:8000/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin123"}'

# Via Client ID + Secret (M2M)
curl -X POST "http://127.0.0.1:8000/api/auth/token" \
  -H "Content-Type: application/json" \
  -d '{"client_id": "checkout-svc", "client_secret": "<client_secret>"}'
```

### 2. Criar Tópico e Assinatura com Filtro e Backoff (cURL)

```bash
TOKEN="<seu_access_token>"

curl -X POST "http://127.0.0.1:8000/api/topics" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "pedido-criado", "description": "Eventos de pedidos"}'

curl -X POST "http://127.0.0.1:8000/api/topics" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "pedido-dlq", "description": "Dead-letter"}'

curl -X POST "http://127.0.0.1:8000/api/subscriptions" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "faturamento-vip",
    "topic_name": "pedido-criado",
    "delivery_type": "pull",
    "ack_deadline_seconds": 15,
    "max_delivery_attempts": 3,
    "retry_backoff_seconds": 2,
    "dead_letter_topic": "pedido-dlq",
    "filter_attributes": {"tier": "vip"}
  }'
```

### 3. Publicar Mensagem (Python `httpx`)

```python
import httpx

TOKEN = "<seu_access_token>"
payload = {
    "payload": {"pedido_id": "PED-1042", "valor": 249.90},
    "payload_type": "json",
    "attributes": {"tier": "vip", "origin": "checkout"},
    "ordering_key": "cliente-42",
}

with httpx.Client(
    base_url="http://127.0.0.1:8000",
    headers={"Authorization": f"Bearer {TOKEN}"},
) as client:
    resp = client.post("/api/topics/pedido-criado/publish", json=payload)
    print(resp.status_code, resp.json())
```

### 4. Subscriber Pull Worker Idempotente (Python `httpx`)

```python
import httpx

TOKEN = "<seu_access_token>"
processed_ids: set[str] = set()

with httpx.Client(
    base_url="http://127.0.0.1:8000",
    headers={"Authorization": f"Bearer {TOKEN}"},
) as client:
    res = client.post("/api/subscriptions/faturamento-vip/pull", json={"max_messages": 5})
    for delivery in res.json()["deliveries"]:
        msg_id = delivery["message"]["message_id"]
        try:
            if msg_id not in processed_ids:
                print("Processando:", delivery["message"]["payload"])
                processed_ids.add(msg_id)
            client.post("/api/subscriptions/faturamento-vip/ack", json={"ack_ids": [delivery["ack_id"]]})
        except Exception:
            client.post("/api/subscriptions/faturamento-vip/nack", json={"ack_ids": [delivery["ack_id"]]})
```

### 5. Subscriber Push Webhook com Verificação HMAC-SHA256 (FastAPI)

```python
import hashlib
import hmac
from fastapi import FastAPI, Header, HTTPException, Request

app = FastAPI()
SECRET = b"super-secret-key"
processed_ids: set[str] = set()

@app.post("/webhook/faturamento")
async def receive_push(request: Request, x_pubsub_signature: str | None = Header(default=None)):
    raw = await request.body()
    expected = "sha256=" + hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
    if not x_pubsub_signature or not hmac.compare_digest(x_pubsub_signature, expected):
        raise HTTPException(status_code=401, detail="Invalid signature")

    body = await request.json()
    msg_id = body["message"]["message_id"]
    if msg_id in processed_ids:
        return {"status": "ok", "duplicate_ignored": True}

    processed_ids.add(msg_id)
    return {"status": "ok"}
```

---

## Testes e Verificação

```powershell
# Backend (20 testes pytest + ruff)
cd backend
uv run pytest -v
uv run ruff check .

# Frontend (typecheck + build)
cd ../frontend
npm run build
```
