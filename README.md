# Lost & Found Detective

An AI-powered Lost & Found matching application built with **Streamlit**, **SQLite**, and **Google Gemini**.

## Features

- **Report Lost or Found Items**: Submit item descriptions, locations, dates, and optional photos.
- **AI Tagging (`agents.py`)**: Uses Gemini to automatically extract structured attributes (category, brand, color, distinguishing features, tags) from descriptions and images.
- **Smart Matching (`matching.py`)**: Scores candidate matches between lost and found items using attribute overlap, location/date proximity, and Gemini semantic scoring.
- **Detective Verification Questions (`agents.py`)**: Generates targeted verification questions to confirm ownership before revealing contact details.

## Project Structure

```
lost-found-product_detective_AI/
├── app.py            # Streamlit UI (all pages)
├── db.py             # SQLite setup and queries
├── agents.py         # Gemini calls: tagging, questions, scoring
├── matching.py       # Match score logic
├── requirements.txt
├── .env              # your API key (never commit this)
├── .gitignore
└── README.md
```

## Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Add your Gemini API key to `.env`:
   ```env
   GEMINI_API_KEY=your_actual_key_here
   ```
3. Run the Streamlit app:
   ```bash
   streamlit run app.py
   ```
