"""
capture_auth_and_upload.py
Captures the OAuth redirect when the user clicks 'Reload' in Chrome,
exchanges the token, and immediately triggers the 3-video batch upload.
"""
import sys
import http.server
import socketserver
import urllib.parse
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from src.upload_batch import main as run_upload_batch

SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.force-ssl'
]
TOKEN_FILE = Path('assets/youtube_token.json')
SECRET_FILE = Path('assets/client_secret.json')

class OAuthCaptureServer(http.server.BaseHTTPRequestHandler):
    captured_url = None

    def do_GET(self):
        print(f"[AUTH SERVER] Incoming GET request: {self.path[:60]}...", flush=True)
        if "code=" in self.path:
            OAuthCaptureServer.captured_url = f"http://localhost:8080{self.path}"
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(b"""
            <html>
            <head><title>Authentication Successful</title></head>
            <body style="font-family: sans-serif; text-align: center; padding-top: 50px; background: #121212; color: #fff;">
                <h1 style="color: #4CAF50;">Authentication Successful!</h1>
                <p>Google OAuth token saved. You may close this tab now.</p>
                <p style="color: #aaa;">Starting YouTube video uploads in the background...</p>
            </body>
            </html>
            """)
        else:
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b"Waiting for authorization code...")

    def log_message(self, format, *args):
        pass

def exchange_and_save(auth_url: str):
    print(f"\n[AUTH] Exchanging authorization code for OAuth tokens...", flush=True)
    # Ensure URL scheme is https for oauthlib compatibility
    https_url = auth_url.replace("http://", "https://")
    flow = InstalledAppFlow.from_client_secrets_file(
        str(SECRET_FILE),
        SCOPES,
        redirect_uri='http://localhost:8080/'
    )
    flow.fetch_token(authorization_response=https_url)
    creds = flow.credentials
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TOKEN_FILE, 'w', encoding='utf-8') as f:
        f.write(creds.to_json())
    print(f"[OK] New YouTube credentials saved to {TOKEN_FILE}!", flush=True)

def main():
    # If URL passed as command line argument
    if len(sys.argv) > 1 and "code=" in sys.argv[1]:
        auth_url = sys.argv[1]
        exchange_and_save(auth_url)
        print("\n[OK] Launching batch upload...", flush=True)
        run_upload_batch()
        return

    # Otherwise, listen on port 8080 for Chrome Reload
    print("=" * 60, flush=True)
    print("[AUTH LISTENER] Listening on http://localhost:8080/ ...", flush=True)
    print("Click 'Reload' on your Chrome browser tab to complete authentication!", flush=True)
    print("=" * 60, flush=True)

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("localhost", 8080), OAuthCaptureServer) as httpd:
        while not OAuthCaptureServer.captured_url:
            httpd.handle_request()

    auth_url = OAuthCaptureServer.captured_url
    exchange_and_save(auth_url)

    print("\n" + "=" * 60, flush=True)
    print("[UPLOAD] Authentication complete! Starting uploads now...", flush=True)
    print("=" * 60, flush=True)
    run_upload_batch()

if __name__ == '__main__':
    main()
