# Database

PostgreSQL 16 with the `pgvector` extension.

| What | Where |
|---|---|
| Schema, as Alembic migrations | [Backend/alembic/versions](../Backend/alembic/versions). They stay with the backend because its Docker image runs them |
| Table definitions in code | [tables.py](../Backend/app/database/tables.py) |
| Table list and rules | [DB-SCHEMA.md](../../02_Documentation/Project_Docs/DB-SCHEMA.md) |
| ER diagram | [ER-DIAGRAM.md](../../02_Documentation/Project_Docs/ER-DIAGRAM.md) |
| Organisers' departments, categories and past cases | [datasets/official](datasets/official) |
| Made-up training data | [datasets](datasets), described in [DATA_DICTIONARY.md](datasets/DATA_DICTIONARY.md) |

Create the tables and load the data, from `01_Source_Code/Backend/`:

```bash
python -m alembic upgrade head
python ../Other_Files/scripts/load_official_data.py
python ../Other_Files/scripts/seed_nanded_hierarchy.py
```
