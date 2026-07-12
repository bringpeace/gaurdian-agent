import os
import hashlib
import logging
import numpy as np
from typing import List

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("guardian.embeddings")

# Read configuration from environment
EMBEDDING_PROVIDER = os.environ.get("EMBEDDING_PROVIDER", "mock").lower()
EMBEDDING_DIMENSION = 768

class EmbeddingService:
    """
    Generates vector embeddings for actions and memory content.
    Supports 'mock' (offline deterministic), 'openai', and 'bedrock' backends.
    """
    
    @staticmethod
    def get_embedding(text: str) -> List[float]:
        """
        Main entry point to get embeddings based on configured provider.
        """
        if EMBEDDING_PROVIDER == "bedrock":
            return EmbeddingService._get_bedrock_embedding(text)
        elif EMBEDDING_PROVIDER == "openai":
            return EmbeddingService._get_openai_embedding(text)
        else:
            return EmbeddingService._get_mock_embedding(text)
            
    @staticmethod
    def _get_mock_embedding(text: str) -> List[float]:
        """
        Generates a deterministic 768-dimensional unit vector using the hash of the text.
        This provides stable results offline without requiring external API calls.
        """
        # Create a stable seed from the SHA-256 hash of the input text
        hasher = hashlib.sha256(text.encode("utf-8"))
        seed = int(hasher.hexdigest(), 16) % (2**32)
        
        # Use numpy with the seed to generate deterministic floats
        rng = np.random.default_rng(seed)
        vec = rng.normal(loc=0.0, scale=1.0, size=EMBEDDING_DIMENSION)
        
        # L2 Normalize the vector to unit length
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
            
        return vec.tolist()

    @staticmethod
    def _get_bedrock_embedding(text: str) -> List[float]:
        """
        Calls AWS Bedrock to retrieve text embeddings.
        Falls back to mock embeddings on failure or configuration error.
        """
        try:
            import boto3
            import json
            
            # Initialize Bedrock client
            session = boto3.Session()
            # Default to titan-embed-text-v1 or v2
            model_id = "amazon.titan-embed-text-v1"
            
            client = session.client(service_name="bedrock-runtime")
            
            body = json.dumps({"inputText": text})
            response = client.invoke_model(
                body=body,
                modelId=model_id,
                accept="application/json",
                contentType="application/json"
            )
            
            response_body = json.loads(response.read().decode("utf-8"))
            embedding = response_body.get("embedding", [])
            
            # Slices/pads to match EMBEDDING_DIMENSION (768)
            return EmbeddingService._adjust_dimension(embedding)
            
        except Exception as e:
            logger.error(f"Bedrock embedding failed: {e}. Falling back to mock embeddings.")
            return EmbeddingService._get_mock_embedding(text)

    @staticmethod
    def _get_openai_embedding(text: str) -> List[float]:
        """
        Calls OpenAI API to generate text embeddings.
        Falls back to mock embeddings on failure.
        """
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            logger.warning("OPENAI_API_KEY not configured. Falling back to mock embeddings.")
            return EmbeddingService._get_mock_embedding(text)
            
        try:
            import requests
            
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            # text-embedding-3-small supports custom dimensions parameter
            data = {
                "input": text,
                "model": "text-embedding-3-small",
                "dimensions": EMBEDDING_DIMENSION
            }
            
            res = requests.post("https://api.openai.com/v1/embeddings", headers=headers, json=data, timeout=5)
            res.raise_for_status()
            
            res_json = res.json()
            embedding = res_json["data"][0]["embedding"]
            return embedding
        except Exception as e:
            logger.error(f"OpenAI embedding failed: {e}. Falling back to mock embeddings.")
            return EmbeddingService._get_mock_embedding(text)

    @staticmethod
    def _adjust_dimension(vec: List[float]) -> List[float]:
        """
        Helper to force vectors to match EMBEDDING_DIMENSION (768) by either
        slicing or zero-padding.
        """
        if len(vec) == EMBEDDING_DIMENSION:
            return vec
        elif len(vec) > EMBEDDING_DIMENSION:
            sliced = vec[:EMBEDDING_DIMENSION]
            # Re-normalize
            arr = np.array(sliced)
            norm = np.linalg.norm(arr)
            if norm > 0:
                arr = arr / norm
            return arr.tolist()
        else:
            padded = vec + [0.0] * (EMBEDDING_DIMENSION - len(vec))
            return padded
