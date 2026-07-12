import os
import sys
import subprocess
import time
import webbrowser
from dotenv import load_dotenv

# Load env variables from .env
load_dotenv()

def print_banner():
    print("=" * 60)
    print("          🛡️  GUARDIAN AGENT - LOCAL DEVELOPMENT RUNNER 🛡️")
    print("=" * 60)

def verify_and_setup_db():
    print("[*] Verifying database connection and applying migrations...")
    try:
        # Run migrations using the system python interpreter
        result = subprocess.run(
            [sys.executable, "-m", "src.db.migrations"],
            capture_output=True,
            text=True,
            check=True
        )
        print("[+] Migrations complete!")
        print(result.stdout)
    except subprocess.CalledProcessError as e:
        print("[-] Migration runner encountered an error:")
        print(e.stderr)
        print("\n[!] Please verify your DATABASE_URL in .env matches a valid CockroachDB instance.")
        sys.exit(1)

def run_api_server():
    print("[*] Starting FastAPI Guardian backend server on http://localhost:8000...")
    try:
        # Launch uvicorn as a subprocess
        p = subprocess.Popen([sys.executable, "-m", "src.main"])
        return p
    except Exception as e:
        print(f"[-] Failed to start API server: {e}")
        sys.exit(1)

def open_dashboard():
    # Wait a moment for server boot
    time.sleep(1.5)
    dashboard_path = os.path.abspath(os.path.join("dashboard", "index.html"))
    print(f"[*] Opening Dashboard UI: file:///{dashboard_path.replace(os.sep, '/')}")
    webbrowser.open(f"file:///{dashboard_path}")

def main():
    print_banner()
    
    # 1. Check for .env file
    if not os.path.exists(".env"):
        print("[!] .env file not found. Copying from .env.example...")
        import shutil
        shutil.copy(".env.example", ".env")
        print("[!] Created .env with default values. Please configure your DATABASE_URL in it.")
        print("[!] Stopping. Configure your database, then run run_local.py again.")
        sys.exit(0)
        
    # 2. Run migrations
    verify_and_setup_db()
    
    # 3. Start uvicorn server
    api_proc = run_api_server()
    
    # 4. Open dashboard in browser
    open_dashboard()
    
    # Keep main thread alive
    print("\n[+] System is fully operational!")
    print("[*] Logs will appear below. Press Ctrl+C to terminate.")
    print("=" * 60)
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[*] Terminating Guardian Agent servers...")
        api_proc.terminate()
        api_proc.wait()
        print("[+] Terminated successfully.")

if __name__ == "__main__":
    main()
