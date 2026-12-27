"""
server.py
---------
Lightweight local HTTP API bridge between the Website View React app and the Python video engine.

Endpoints:
    POST /api/render  - Receives script text from playground, triggers main.py, and returns render status.
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import subprocess
import sys
from pathlib import Path

PORT = 8000

class RenderBridgeHandler(BaseHTTPRequestHandler):
    def _send_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS, GET')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def do_POST(self):
        if self.path == '/api/render':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            
            try:
                payload = json.loads(post_data.decode('utf-8'))
                script_text = payload.get('script', '')
                fast_mode = payload.get('fast', True)
                
                if not script_text.strip():
                    self.send_response(400)
                    self._send_cors_headers()
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({'error': 'Empty script provided'}).encode('utf-8'))
                    return
                
                # Save script to temp file
                input_dir = Path('data/input')
                input_dir.mkdir(parents=True, exist_ok=True)
                script_file = input_dir / 'playground_script.txt'
                
                with open(script_file, 'w', encoding='utf-8') as f:
                    f.write(script_text)
                
                # Execute main.py
                cmd = [sys.executable, 'main.py', str(script_file)]
                if fast_mode:
                    cmd.append('--fast')
                
                print(f"\n[SERVER] Executing: {' '.join(cmd)}")
                result = subprocess.run(cmd, capture_output=True, text=True)
                
                if result.returncode == 0:
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        'status': 'success',
                        'message': 'Video rendered successfully!',
                        'stdout': result.stdout
                    }).encode('utf-8'))
                else:
                    self.send_response(500)
                    self._send_cors_headers()
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        'status': 'error',
                        'error': result.stderr or result.stdout
                    }).encode('utf-8'))

            except Exception as e:
                self.send_response(500)
                self._send_cors_headers()
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'status': 'error', 'error': str(e)}).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

def run_server():
    server_address = ('', PORT)
    httpd = HTTPServer(server_address, RenderBridgeHandler)
    print(f"[SERVER] Web-to-Python Bridge running at http://localhost:{PORT}")
    print("[SERVER] Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[SERVER] Server stopped.")

if __name__ == '__main__':
    run_server()
