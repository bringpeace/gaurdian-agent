import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

# Initialize FastAPI application
app = FastAPI(
    title="Guardian Agent Security API",
    description="Supervisory API protecting agent memory integrity and inter-agent trust.",
    version="1.0.0"
)

# Enable CORS for local development and dashboard hosting
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins for local/S3 static dashboard
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes (to be imported after router definition)
from src.api.routes import router
app.include_router(router)

# Mangum wrapper for AWS Lambda execution compatibility
handler = Mangum(app)
