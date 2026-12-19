import os
from dotenv import load_dotenv

load_dotenv()

from app.whatsapp.webhook import app

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    print(f"Malekesa Agent running on http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)