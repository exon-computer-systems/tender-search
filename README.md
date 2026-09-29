# Tender Search

## Introduction

When salesmen search for tenders that might be interesting for the company they work for, they must often go through many offers that do not suit the types of offers they look for. This application tackles this problem by providing salesmen with a webtool, that can optimize this process. The tool collects tenders from e-Zamówienia - Polish goverment's platform by selected date range, and they can be filtered by phrases contained in their titles, contracting authorities' names, names of cities, and CPV codes, which can save salesmen's time.

## Technologies

- Python 3.14
- TypeScript ^7.0.2
- FastAPI >=0.115,<1.0
- React ^19.2.7
- SQLite 3.51.0
- httpx >=0.27,<1.0
- Cookie-based sessions + PBKDF2 password hashing (hashlib, Python 3.14 stdlib)


## Run

### macOS / Linux

```bash
cd tender-search
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

In another terminal:

```bash
cd tender-search/frontend
npm install
npm run dev
```

### Windows

```bat
cd tender-search
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

In another terminal:

```bat
cd tender-search\frontend
npm install
npm run dev
```

The frontend will likely start at the following address: `http://localhost:5173`, and the backend on `http://localhost:8000`. (These modules will be launched on the given addresses if the addresses are not busy. If they are busy, the modules will run on other addresses and you will be informed about it in the terminals you used to execute the commands mentioned above. Use those addresses that the terminals provided you.)