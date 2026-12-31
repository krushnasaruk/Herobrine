# Installation guide

Run every command from the project folder, the one that contains `01_Source_Code/`. The commands are for Linux, macOS or WSL on Windows. Needed programs: [Requirements.txt](Requirements.txt).

## 1. Install the packages

```bash
python3.11 -m venv 01_Source_Code/Backend/.venv-dev
. 01_Source_Code/Backend/.venv-dev/bin/activate
pip install -r 06_Setup_Instructions/Requirements.txt
(cd 01_Source_Code/Frontend && npm ci)
```

## 2. Quick check without any setup

This runs all seven extensions on a temporary database with mock AI. No API key and no Docker are needed.

```bash
python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py
```

It ends with `All seven extensions passed.`

## 3. Start the database and create the settings

```bash
export POSTGRES_PASSWORD=choose-a-local-password
docker compose -f 01_Source_Code/docker-compose.yml up -d postgres
cp -n 01_Source_Code/.env.example 01_Source_Code/Backend/.env
```

Edit `01_Source_Code/Backend/.env` as shown in [Environment_Configuration.md](Environment_Configuration.md).

## 4. Load the data and start the API

```bash
cd 01_Source_Code/Backend
python -m alembic upgrade head
python ../Other_Files/scripts/load_official_data.py
python ../Other_Files/scripts/seed_nanded_hierarchy.py
python ../Other_Files/scripts/seed_demo_staff.py
python -m uvicorn app.main:app --port 8000
```

## 5. Start the worker and the website

In two more terminals, each from the project folder:

```bash
cd 01_Source_Code/Backend && . .venv-dev/bin/activate && python -m app.worker
```

```bash
cd 01_Source_Code/Frontend && npm run dev
```

Open `http://localhost:3000`. The API reference is at `http://127.0.0.1:8000/docs`.

## 6. Run the tests

```bash
(cd 01_Source_Code/Backend && python -m pytest -q)
(cd 01_Source_Code/Frontend && npm test && npm run build)
```

One backend test decodes photos, video and voice and also needs `pip install av`.

## If something fails

| Problem | Solution |
|---|---|
| `password authentication failed` | The password in `DATABASE_URL` must equal `POSTGRES_PASSWORD` from the first start of the database |
| Port 5432, 8000 or 3000 is in use | Stop the other program first |
| "Too many requests" while changing roles | Raise `RATE_LIMIT_REQUESTS_PER_MINUTE` in `.env` |
| XGBoost cannot find `libomp` on macOS | `brew install libomp` |

Hosting: [DEPLOYMENT.md](../02_Documentation/Project_Docs/DEPLOYMENT.md). Phone app: [mobile/README.md](../01_Source_Code/Other_Files/mobile/README.md).
