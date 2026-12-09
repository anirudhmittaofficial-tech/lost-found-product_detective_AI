import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY", "").strip()
genai.configure(api_key=api_key)

model = genai.GenerativeModel("gemini-2.5-flash")

if __name__ == "__main__":
    response = model.generate_content("Reply with OK")
    print(response.text)
