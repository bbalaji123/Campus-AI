# University Chatbot

The React/Vite frontend provides the student chatbot, student escalation status,
and the admin question-review queue. Students can chat, send feedback, and
escalate unanswered questions; admins can review and answer escalations.

## Run locally

Install dependencies and start the frontend:

```powershell
npm install
npm run dev
```

By default, the frontend expects the Node API at
`http://localhost:5000/api` and the Python chatbot at
`http://localhost:8000`. Configure `VITE_API_BASE_URL` and `VITE_AI_API_URL`
when using different addresses. Start the Node and Python services using the
instructions in `../backend/README_FASTAPI_CHATBOT.md`.

## Build

```powershell
npm run build
```
