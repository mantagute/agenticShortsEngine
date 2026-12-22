# Guia de Deploy (VPS) & Configuração de Plataformas

Runbook prático para subir o **Agentic Shorts Engine (v0.1)** em produção 24/7 e ativar as integrações *opt-in* de publicação multi-plataforma.

---

## 1. Deploy em VPS Linux (24/7 com 1 comando)

### Hardware recomendado
- **Mínimo:** 2 vCPUs e **4 GB RAM** (Chromium/Remotion consome pico de ~1,5–2 GB durante o render).
- **Opção gratuita:** **Oracle Cloud Always Free** (ARM `VM.Standard.A1.Flex`, até 4 OCPUs e 24 GB RAM).
- **Opção paga barata (~US$ 5–8/mês):** Hetzner Cloud (`CAX21` ou `CPX21`).

### Passo a passo na VPS

```bash
# 1. Instalar Docker Engine + Compose plugin (Ubuntu/Debian)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
# Saia e entre novamente via SSH

# 2. Clonar repositório e criar .env de produção
git clone https://github.com/mantagute/agenticShortsEngine.git
cd agenticShortsEngine
cp .env.example .env
nano .env   # Preencha chaves (GEMINI_API_KEY, GROQ_API_KEY, TELEGRAM_*, INTERNAL_TOKEN, senhas do Postgres)
```

### Enviar sprites 3D da sua máquina local (fora do Git)

```bash
# Rode no seu Mac, na raiz do projeto:
rsync -avz --progress assets/sprites_3d/ usuario@IP_DA_VPS:~/agenticShortsEngine/assets/sprites_3d/
```

### Subir os 4 serviços em rede privada

```bash
# Na VPS, dentro de ~/agenticShortsEngine:
docker compose --profile prod up -d --build
docker compose --profile prod ps

# Healthcheck local (porta vinculada apenas a 127.0.0.1 — nada exposto na internet!)
curl -s http://127.0.0.1:8000/health
```

### Comandos úteis de operação

```bash
# Acompanhar logs
docker compose --profile prod logs -f telegram-bot
docker compose --profile prod logs -f pipeline-worker

# Atalhos manuais em um episódio específico
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --resynth <EPISODE_KEY>
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --rerender <EPISODE_KEY>

# Atualizar versão após git push
git pull && docker compose --profile prod up -d --build
```

---

## 2. YouTube Shorts (YouTube Data API v3 — 2 Projetos GCP)

Cada projeto GCP entrega **10.000 unidades/dia gratuitas**. Como 1 upload consome `1.600` unidades, manter 1 projeto para **BR** e 1 para **US** garante **20.000 unidades/dia** grátis (folga para `4 uploads/dia` + leitura de métricas e comentários).

1. No [Google Cloud Console](https://console.cloud.google.com/), crie 2 projetos: `ase-youtube-br` e `ase-youtube-us`.
2. Em cada um, ative **YouTube Data API v3**.
3. Configure a **Tela de permissão OAuth** (modo *External*, adicione sua conta Google em *Test users*).
4. Crie uma credencial **OAuth Client ID** tipo **Desktop app** (`client_id` + `client_secret`).
5. Gere o `refresh_token` localmente (uma única vez por canal) com os escopos:
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/youtube.force-ssl` *(para `commentThreads.list` e `videos.list`)*

```python
# Snippet avulso (instale google-auth-oauthlib apenas localmente para gerar o token)
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
creds = flow.run_local_server(port=0)
print("REFRESH_TOKEN=", creds.refresh_token)
```

6. Preencha no `.env`:
   ```dotenv
   YOUTUBE_BR_CLIENT_ID=...
   YOUTUBE_BR_CLIENT_SECRET=...
   YOUTUBE_BR_REFRESH_TOKEN=...
   YOUTUBE_DEFAULT_PRIVACY=private
   ```
   *(Projetos não auditados têm uploads travados em `private` pelo Google. Assim que aprovarem a auditoria gratuita da YouTube API, mude para `public`.)*

---

## 3. TikTok (Content Posting API v2)

1. Crie um app no [TikTok for Developers](https://developers.tiktok.com/).
2. Adicione o produto **Content Posting API** e os escopos `video.upload` (Inbox/Draft) ou `video.publish` (Direct Post).
3. Complete o fluxo OAuth para obter o `access_token` da conta BR e/ou US.
4. Preencha no `.env`:
   ```dotenv
   TIKTOK_BR_ACCESS_TOKEN=...
   TIKTOK_PUBLISH_MODE=draft
   ```
   *(Recomendado iniciar em `draft`: não exige auditoria prévia do TikTok e envia o vídeo pronto para os **Rascunhos do app**, onde você pode anexar áudio em alta ou link de TikTok Shop em 1 toque.)*

---

## 4. Instagram Reels (Meta Graph API + Cloudflare R2)

A Meta exige uma **URL HTTPS pública** para puxar o `.mp4`:

1. Crie um bucket gratuito no **Cloudflare R2** (`10 GB` grátis, zero taxa de egresso) e exponha a pasta `episodes/` via domínio público ou `r2.dev` (`PUBLIC_MEDIA_BASE_URL`).
2. Converta o Instagram para conta **Creator/Business** e vincule a uma Página do Facebook.
3. No [Meta for Developers](https://developers.facebook.com/), crie um app *Business*, ative **Instagram Graph API** e gere um **System User Token** (longa duração) com permissões `instagram_basic`, `instagram_content_publish` e `pages_read_engagement`.
4. Obtenha o `INSTAGRAM_BR_ACCOUNT_ID` e preencha no `.env`:
   ```dotenv
   PUBLIC_MEDIA_BASE_URL=https://media.seudominio.com
   INSTAGRAM_BR_ACCOUNT_ID=...
   INSTAGRAM_BR_ACCESS_TOKEN=...
   ```

---

## 5. Segurança do Telegram HITL em Produção

- **Antes do go-live:** se o token do `@BotFather` já foi colado em chats/logs de desenvolvimento, envie `/revoke` no `@BotFather`, gere um novo token e atualize apenas o `.env` da VPS.
- **Push agendado:** o `telegram-bot` envia automaticamente roteiros (`SCRIPTED`) e vídeos (`AWAITING_APPROVAL`) **2× ao dia (`09:00` e `21:00` em `America/Sao_Paulo`)**.
- **Comandos sob demanda:** `/pending`, `/videos`, `/edit <episode_key> <idx> <texto>`, `/cancel`.
