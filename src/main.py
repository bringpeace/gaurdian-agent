import os
import uvicorn
from dotenv import load_dotenv

# Load environment variables from .env file (if it exists)
load_dotenv()

# Import the FastAPI application
from src.api.app import app

def start():
    """
    Local development runner.
    """
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    
    # Run uvicorn server locally
    uvicorn.run(
        "src.api.app:app",
        host=host,
        port=port,
        reload=True
    )

if __name__ == "__main__":
    start()
