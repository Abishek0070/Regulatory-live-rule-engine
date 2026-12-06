"""Verify configured Gemini access without logging credentials or provider errors."""
import os
from dotenv import load_dotenv
from google import genai


def main():
    load_dotenv()
    with genai.Client(api_key=os.environ["GOOGLE_API_KEY"]) as client:
        model=os.getenv("GEMINI_MODEL")
        if model:
            response=client.models.generate_content(model=model,contents="Return the single word OK.")
            print("Configured model returned text:",bool(response.text))
        else:
            available=[m.name for m in client.models.list() if "generateContent" in (m.supported_actions or [])]
            print("Set GEMINI_MODEL locally. Available models:",available[:12])


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"Gemini check failed: {type(error).__name__}, code {getattr(error,'code','unknown')}") from None
