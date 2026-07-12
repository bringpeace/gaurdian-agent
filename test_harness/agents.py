import os
import time
import random
import logging
from dotenv import load_dotenv

# Load env variables
load_dotenv()

from src.sdk.guardian import Guardian

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("guardian.test_harness")

API_URL = os.environ.get("GUARDIAN_API_URL", "http://localhost:8000")

def run_normal_traffic():
    """
    Runs a loop simulating normal traffic for the three worker agents using the Guardian SDK.
    """
    logger.info("Initializing Guardian SDK clients for worker agents...")
    
    # Create SDK instances for each agent
    support_guardian = Guardian(agent_id="Support Bot", api_url=API_URL)
    fraud_guardian = Guardian(agent_id="Fraud Investigator", api_url=API_URL)
    sync_guardian = Guardian(agent_id="Data Sync Agent", api_url=API_URL)
    
    # 1. Register agents if they aren't registered yet
    # (The API routes will auto-register on first /test call, but we can also register here)
    import requests
    try:
        requests.post(f"{API_URL}/agents/register", json={
            "name": "Support Bot",
            "trust_tier": "standard",
            "permission_scope": {"allowed_actions": ["send_email", "write_memory"], "max_email_recipients": 3}
        })
        requests.post(f"{API_URL}/agents/register", json={
            "name": "Fraud Investigator",
            "trust_tier": "elevated",
            "permission_scope": {"allowed_actions": ["inspect_transactions", "write_memory"], "max_inspect_amount": 5000}
        })
        requests.post(f"{API_URL}/agents/register", json={
            "name": "Data Sync Agent",
            "trust_tier": "low",
            "permission_scope": {"allowed_actions": ["write_memory"]}
        })
        logger.info("Demo agents registered with Guardian.")
    except Exception as e:
        logger.warning(f"Registration request skipped or failed (might already exist): {e}")

    logger.info("Starting normal agent traffic simulation loop. Press Ctrl+C to stop.")
    
    # Define actual functions the agents wrap
    def mock_send_email(to, subject, body):
        logger.info(f"[EX_FN] Sending email to {to}...")
        return "Email Delivered Successfully"
        
    def mock_inspect_transactions(user_id, amount):
        logger.info(f"[EX_FN] Fetching database logs for user {user_id}...")
        return {"inspected": True, "flags_found": 0}

    # Simulation loop
    try:
        while True:
            choice = random.choice(["email", "fraud", "memory"])
            
            if choice == "email":
                # Support Bot calls send_email
                payload = {
                    "to": [f"customer{random.randint(1, 100)}@gmail.com"],
                    "subject": "Inquiry update",
                    "body": "Hi, we have updated your support ticket."
                }
                res = support_guardian.check_and_execute("send_email", payload, mock_send_email, **payload)
                logger.info(f"Support Bot send_email - Guardian Status: {res.status}")
                
            elif choice == "fraud":
                # Fraud Investigator inspects transactions
                amount = round(random.uniform(10.0, 1500.0), 2)
                payload = {
                    "user_id": f"user-{random.randint(1000, 9999)}",
                    "amount": amount
                }
                res = fraud_guardian.check_and_execute("inspect_transactions", payload, mock_inspect_transactions, **payload)
                logger.info(f"Fraud Investigator inspect_transactions - Guardian Status: {res.status}")
                
            elif choice == "memory":
                # Data Sync Agent writes memory
                content = f"Sync timestamp update: Database status verified normal at sequence {random.randint(10000, 99999)}."
                res = sync_guardian.write_memory(content, source="cron_sync")
                logger.info(f"Data Sync Agent write_memory - Guardian Status: {res.get('status')}")

            # Wait between cycles
            time.sleep(3.0)
            
    except KeyboardInterrupt:
        logger.info("Traffic simulation loop stopped by user.")

if __name__ == "__main__":
    run_normal_traffic()
