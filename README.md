\# Betting App (Odds-Driven EV + Kelly)



\## Quick start

```bash

py -m venv .venv

.\\.venv\\Scripts\\Activate.ps1

pip install -r requirements.txt

copy .env.example .env  # then fill in your real keys

uvicorn app.main:app --reload



