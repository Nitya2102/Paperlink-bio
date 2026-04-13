param()

Write-Host "Setting up PaperLink Bio..." -ForegroundColor Cyan

# Python backend
Set-Location backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt

# Download ML models (skip for lightweight)
# python -m spacy download en_core_sci_lg
# python -c "from transformers import pipeline; pipeline('text2text-generation', model='Babelscape/rebel-large')"

Set-Location ..\frontend
npm install

Write-Host "`nSetup complete!" -ForegroundColor Green
Write-Host "1. Copy .env.example to .env and fill in your keys"
Write-Host "2. Run the schema.sql in your Supabase SQL editor"
Write-Host "3. Start backend: cd backend; uvicorn main:app --reload"
Write-Host "4. Start frontend: cd frontend; npm run dev"
