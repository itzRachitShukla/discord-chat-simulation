"""
auth_server.py
Resilient YouTube OAuth local server that avoids MismatchingStateError.
Captures the redirect code directly on http://localhost:8080/ and saves assets/youtube_token.json.
"""
import sys
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from src.youtube_uploader import SCOPES, TOKEN_FILE

SECRET_FILE = Path('assets/client_secret.json')
PORT = 8080

flow = InstalledAppFlow.from_client_secrets_file(
    str(SECRET_FILE),
    scopes=SCOPES,
    redirect_uri=f'http://localhost:{PORT}/'
)

auth_url, state = flow.authorization_url(prompt='consent', access_type='offline')

# Save auth_url cleanly to file
Path("assets/auth_url.txt").write_text(auth_url, encoding="utf-8")

print("\n" + "=" * 60, flush=True)
print("AUTH_URL_START", flush=True)
print(auth_url, flush=True)
print("AUTH_URL_END", flush=True)
print("=" * 60, flush=True)
print(f"Waiting for OAuth redirect on http://localhost:{PORT}/ ...", flush=True)

class OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(query)

        if 'code' in params:
            code = params['code'][0]
            try:
                # Exchange code for credentials using flow
                flow.fetch_token(code=code)
                creds = flow.credentials

                TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
                with open(TOKEN_FILE, 'w', encoding='utf-8') as f:
                    f.write(creds.to_json())

                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(b"<h1>Authorization Successful!</h1><p>You can close this tab now. Returning to upload pipeline...</p>")
                print("\n[OK] Successfully received OAuth token and saved to assets/youtube_token.json!", flush=True)
                
                # Exit server after successful auth
                import threading
                threading.Thread(target=lambda: sys.exit(0)).start()
                return

            except Exception as e:
                self.send_response(500)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(f"<h1>Auth Error</h1><p>{e}</p>".encode('utf-8'))
                print(f"\n[ERROR] Token exchange failed: {e}", flush=True)
                return

        self.send_response(400)
        self.end_headers()
        self.wfile.write(b"Missing code in callback.")

def main():
    server = HTTPServer(('localhost', PORT), OAuthCallbackHandler)
    server.handle_request()

if __name__ == '__main__':
    main()
