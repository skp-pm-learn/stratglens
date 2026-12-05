# stratglens-api

A FastAPI service.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000 and the interactive docs at http://127.0.0.1:8000/docs.

## Layout

```
stratglens-api/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI app + routes
│   └── config.py        # settings
├── tests/
│   └── test_main.py
├── requirements.txt
├── .gitignore
└── README.md
```
