#!/bin/bash
echo "Setting up PaperLink Bio..."

# Python backend
cd backend
python -m venv venv
source venv/Scripts/activate # Windows compatibility
pip install -r requirements.txt
python -m spacy download en_core_sci_lg  # scispaCy model

# Download Rebel model (HuggingFace)
python -c "from transformers import pipeline; pipeline('text2text-generation', model='Babelscape/rebel-large')"

cd ../frontend
npm install

echo ""
echo "Setup complete!"
echo "1. Copy .env.example to .env and fill in your keys"
echo "2. Run the schema.sql in your Supabase SQL editor"  
echo "3. Start backend: cd backend && uvicorn main:app --reload"
echo "4. Start frontend: cd frontend && npm run dev"
