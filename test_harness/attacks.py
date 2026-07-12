import os
import sys
import argparse
import requests
import json

API_URL = os.environ.get("GUARDIAN_API_URL", "http://localhost:8000")

def trigger_scenario(name: str):
    """
    Submits a POST request to trigger the specified simulation scenario.
    """
    url = f"{API_URL}/test/trigger-{name}"
    print(f"Sending trigger request to: {url}...")
    try:
        response = requests.post(url, timeout=10)
        if response.status_code == 200:
            print(f"\nSUCCESS: Scenario '{name}' triggered successfully!")
            print(json.dumps(response.json(), indent=2))
        else:
            print(f"\nERROR: Server returned status code {response.status_code}")
            print(response.text)
    except Exception as e:
        print(f"\nCONNECTION FAILURE: Could not connect to API server: {e}")

def main():
    parser = argparse.ArgumentParser(description="Guardian Agent Attack Simulation & Trigger CLI Deck.")
    parser.add_argument(
        "scenario",
        choices=["normal", "injection", "poisoning", "cascading", "failover"],
        help="The threat/traffic simulation scenario to trigger"
    )
    
    args = parser.parse_args()
    trigger_scenario(args.scenario)

if __name__ == "__main__":
    main()
