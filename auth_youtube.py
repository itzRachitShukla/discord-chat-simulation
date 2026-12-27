import sys
import os
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.force-ssl'
]
TOKEN_FILE = Path('assets/youtube_token.json')
SECRET_FILE = Path('assets/client_secret.json')

def main():
    print("=" * 60, flush=True)
    print("  YouTube OAuth2 Interactive Login", flush=True)
    print("=" * 60, flush=True)
    if not SECRET_FILE.exists():
        print(f"Error: {SECRET_FILE} not found!", flush=True)
        return

    flow = InstalledAppFlow.from_client_secrets_file(str(SECRET_FILE), SCOPES)
    print("\nStarting local authentication server...", flush=True)
    print("Your browser should open automatically. If not, copy the link displayed.", flush=True)
    creds = flow.run_local_server(port=0, open_browser=True)
    
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TOKEN_FILE, 'w', encoding='utf-8') as token:
        token.write(creds.to_json())
    print("\n[SUCCESS] YouTube credentials saved to assets/youtube_token.json!", flush=True)

if __name__ == '__main__':
    main()
