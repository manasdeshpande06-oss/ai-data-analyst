# Running the AI Data Analyst Application

## Prerequisites
- Python 3.9+ installed
- PostgreSQL database available (update connection settings in `app/config.py` if needed)
- Virtual environment activated (`source .venv/bin/activate`)

## Steps
1. **Install dependencies** (if not already done):
   ```bash
   pip install -r requirements.txt
   ```
2. **Run the FastAPI server**:
   ```bash
   uvicorn app.main:app --reload
   ```
   - The API will be accessible at `http://127.0.0.1:8000`.
   - Swagger UI documentation is available at `http://127.0.0.1:8000/docs`.

3. **Optional: Seed the database** (run once to populate sample data):
   ```bash
   python database/seed.py
   ```

## Quick Test
You can test the API with curl:
```bash
curl -X POST "http://127.0.0.1:8000/query" -H "Content-Type: application/json" -d '{"question": "Show total sales by month"}'
```

Enjoy analyzing your data!
