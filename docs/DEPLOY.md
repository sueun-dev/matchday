# Deploying MatchDay

Two paths. The **demo** is the fastest way to a working hosted URL for judges; **live** wires
in real Gemini + MongoDB Atlas via the MongoDB MCP server.

---

## A. Demo URL (zero dependencies, always works)

The engine + UI run on the Python standard library, so a judge-facing URL is one container away.

### Google Cloud Run (recommended — it's a Google hackathon)

```bash
gcloud run deploy matchday \
  --source . \
  --allow-unauthenticated \
  --region us-central1
```

The included [`Dockerfile`](../Dockerfile) runs `python -m matchday.cli serve` and honours
Cloud Run's `$PORT`. That's it — the demo runs in `MATCHDAY_MODE=offline`, so it needs no keys
and can't break in front of a judge.

Locally: `./run.sh` → http://localhost:8042.

---

## B. Live mode (Gemini + ADK + MongoDB MCP + Atlas)

### 1. MongoDB Atlas

1. Create a free **M0** cluster at <https://www.mongodb.com/cloud/atlas>.
2. Add a database user + allow your deploy IP.
3. Export the seed and import it:

   ```bash
   python3 -m matchday.cli seed-dump out/
   for c in cities venues matches transit lodging fans; do
     mongoimport --uri "$MDB_URI" --db matchday --collection $c --file out/$c.json
   done
   ```

### 2. The MongoDB MCP server (the partner integration)

Live mode talks to the official server over stdio — needs Node.js on the host:

```bash
export MDB_MCP_CONNECTION_STRING="mongodb+srv://USER:PASS@cluster/.../matchday"
# MatchDay launches it for you via: npx -y mongodb-mcp-server --connectionString $MDB_MCP_CONNECTION_STRING
```

### 3. Gemini

```bash
pip install -e '.[live]'          # google-adk, google-genai, mcp, pymongo
export GOOGLE_API_KEY=...          # AI Studio key, or use Vertex AI ADC
export MATCHDAY_MODEL=gemini-2.5-flash   # optional; defaults to a current Gemini flash model
```

> 💳 The hackathon offers **$100 in Google Cloud credits** — apply via the form linked on the
> Devpost page (deadline **June 4, 2026**) if you have a GCP account.

### 4. Run live

```bash
export MATCHDAY_MODE=live
./run.sh                           # same UI, now Gemini brain + MongoDB MCP over Atlas
```

For Cloud Run live: uncomment the Node + `pip install '.[live]'` lines in the `Dockerfile`,
and set `MATCHDAY_MODE=live`, `GOOGLE_API_KEY`, `MDB_MCP_CONNECTION_STRING` as Cloud Run
env vars / secrets.

### 5. The Agent Builder (ADK) form

```bash
adk web                            # opens the ADK playground for matchday.agent.adk_agent:root_agent
# or: adk run matchday.agent.adk_agent
```

This is the deployable Agent Engine artifact — a Gemini `LlmAgent` with the MongoDB MCP
toolset attached.

---

## Notes

- The offline brain is the live brain's fallback, so even in live mode a transient Gemini
  error degrades to a deterministic plan instead of failing.
- Never commit `GOOGLE_API_KEY` or the Atlas connection string — use Cloud Run secrets.
