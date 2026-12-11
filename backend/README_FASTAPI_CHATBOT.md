# University AI Chatbot FastAPI Service

This service is a local/offline RAG chatbot for university support data.

## Architecture

Questions follow normalization -> retrieval -> answer generation -> trust
assessment -> AUTO, VERIFY, or HUMAN routing. The current offline answer
adapter is extractive; it does not call a generative LLM.

Set `LLM_PROVIDER=openai` to use the hosted OpenAI Responses API. The configured
model defaults to `gpt-6.2-sol`; the offline extractive provider remains the
default for local runs unless explicitly enabled. The hosted request receives
the question and retrieved passages, and uses `store: false`. This does not
disable all provider-side retention: OpenAI documents default abuse-monitoring
log retention of up to 30 days. Confirm university approval before sending
student or other sensitive information to a hosted provider.

Trust uses evidence (E), answer confidence (C), query risk (R), and source
reliability (S). `TRUST_MODE` supports `geometric`, `weighted_average`, and
`threshold_only`. Critical/high-risk queries and weak evidence route to HUMAN.

- Embeddings: sentence-transformers all-MiniLM-L6-v2
- Vector Search: FAISS cosine similarity
- Sentiment: transformers sentiment-analysis pipeline
- Translation: langdetect + MarianMT models
- Speech:
  - Text to Speech: pyttsx3
  - Speech to Text: Vosk (optional model path)

## Project Structure

backend/
- app/main.py
- app/model.py
- app/search.py
- app/data_loader.py
- app/config.py
- app/llm.py
- app/trust_router.py
- app/sentiment.py
- app/translation.py
- app/speech.py
- data/university_data.txt
- data/admin_answers.txt (created when an admin resolves a ticket)
- logs/decisions.jsonl (created at runtime)
- eval/queries.csv
- requirements.txt
- Procfile
- runtime.txt

## Local Setup (Python 3.10)

Run these commands from the `backend` directory.

1. Create and activate a virtual environment:
   - Windows PowerShell:
     - py -3.10 -m venv .venv
     - .\\.venv\\Scripts\\Activate.ps1
2. Install dependencies:
   - pip install -r requirements.txt
3. Configure `.env` in the backend directory (do not commit it). For hosted
   model generation, add:
   - `LLM_PROVIDER=openai`
   - `LLM_MODEL=gpt-6.2-sol`
   - `OPENAI_API_KEY=<your API key>`
4. Start API:
   - uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
5. Health check:
   - GET http://localhost:8000/health

## Node API

The Node API provides account registration/login, chat feedback, student
escalations, and the admin review queue. In a separate terminal, from the
`backend` directory, install dependencies and start it:

```powershell
npm install
npm start
```

Set `MONGODB_URI` and `JWT_SECRET` in the local environment before starting the
API. It listens on port 5000 by default.

## Chat API

### POST /chat and /ask

Request JSON:
{
  "question": "What is the admission deadline?",
  "language": "en"
}

Response JSON:
{
  "reply": "Admissions open for undergraduate programs from April to June each year.",
  "sentiment": "neutral",
  "confidence": 0.76
}

The response retains `reply`, `sentiment`, and `confidence`, and adds `route`,
`trust`, `factors`, `source`, and a HUMAN-only `ticket`.

HUMAN responses are recorded as tickets for administrator review.

## Admin tickets

Set `ADMIN_API_KEY`. Send it as `X-API-Key` to:

- `GET /admin/tickets`
- `POST /admin/tickets/{id}/resolve` with `{ "answer": "..." }`
- `POST /admin/reload`

Resolved answers are appended as approved FAQ blocks and become searchable after
reload.

## Dataset metadata

The loader supports `-----` blocks with `CATEGORY`, `TOPIC`, `SOURCE`, `TYPE`,
and `UPDATED` fields, and still supports the original blank-line format. To
metadata-tag a new dataset without changing its body, run:

```powershell
python ..\scripts\add_metadata.py path\to\university.txt
```

Review the printed block list manually before committing the result.

## Evaluation

Review `eval/queries.csv`, then run:

```powershell
python eval\run_eval.py
```

The script reports routing accuracy, unsafe-AUTO rate, escalation rate, and
answer match rate. Its retrieval-only baseline is reported separately as a
retrieval hit rate; that is not an answer-accuracy comparison.

Run the unit tests from the `backend` directory with:

```powershell
python -m pytest tests
```

## Voice Endpoints

- POST /speech/synthesize
  - body: { "text": "hello" }
  - returns: { "audio_base64": "..." }

- POST /speech/transcribe
  - form-data file upload (wav)
  - requires VOSK_MODEL_PATH to be configured

## Deployment

### Render (Backend)

1. Create a new Web Service from backend folder.
2. Environment:
   - Python version from runtime.txt (3.10.14)
3. Build command:
   - pip install -r requirements.txt
4. Start command:
   - uvicorn app.main:app --host 0.0.0.0 --port $PORT
5. In the Render dashboard, set `LLM_PROVIDER=openai` and
   `LLM_MODEL=gpt-6.2-sol`. Add `OPENAI_API_KEY` as a secret environment
   variable; never commit or paste the key into source control.

### Vercel (Frontend)

1. Deploy frontend folder to Vercel.
2. Add environment variable in Vercel:
   - VITE_AI_API_URL=https://your-render-service.onrender.com
3. Redeploy frontend.

## Frontend Integration Notes

- Existing chatbot page was upgraded to Material UI.
- It now calls FastAPI /chat endpoint.
- Voice input uses browser SpeechRecognition API.
- Voice output calls FastAPI /speech/synthesize endpoint.
- Language selector sends en/hi/te to backend.

## Dataset Notes

- Edit data/university_data.txt to improve answer coverage.
- Keep one sentence per line.
- Add multiple paraphrases for better retrieval quality.
