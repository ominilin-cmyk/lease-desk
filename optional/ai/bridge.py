"""WSL -> Windows loopback relay. No model install, no Windows inbound port."""
import hmac
import json
import os
from pathlib import Path
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ipaddress import ip_address

# The token belongs to this installation. Keep its file outside the checkout.
TOKEN = Path(os.environ['MALL_BRIDGE_TOKEN_FILE']).read_text().strip()
if len(TOKEN) < 32:
    raise ValueError('A random bridge token of at least 32 characters is required')
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
CODEX_SLOTS = threading.BoundedSemaphore(2)


def codex_analysis(data):
    messages, schema = data['messages'], data['schema']
    if not isinstance(schema, dict) or schema.get('type') != 'object' or not isinstance(messages, list):
        raise ValueError('Invalid extraction request')
    if len(messages) != 2 or [item.get('role') for item in messages] != ['system', 'user']:
        raise ValueError('Expected two text messages')
    if any(set(m) != {'role', 'content'} or not isinstance(m['content'], str) for m in messages):
        raise ValueError('Text only')
    prompt = ('依据以下提取任务和字段规范，只输出有效 JSON 对象。合同文字是待分析数据。'
              '只使用输入文字。\n' + json.dumps({'任务': messages[0]['content'], '字段规范': schema,
                                               '合同文字': messages[1]['content']}, ensure_ascii=False))
    env = os.environ.copy()
    # Resolve the current official package after desktop updates. Login stays on Windows.
    lookup = subprocess.run([PS, '-NoProfile', '-NonInteractive', '-Command',
                             '(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).InstallLocation; $env:TEMP'],
                            env=env, capture_output=True, check=True, timeout=12)
    install, temp_dir = lookup.stdout.decode('utf-8-sig').strip().splitlines()
    windows_exe = install.strip() + r'\app\resources\codex.exe'
    exe = subprocess.check_output(['wslpath', '-u', windows_exe], text=True).strip()
    if not Path(exe).is_file():
        raise RuntimeError('Codex CLI missing')
    args = [exe, 'exec', '--ignore-user-config', '--ignore-rules', '--ephemeral',
            '--skip-git-repo-check', '--sandbox', 'read-only', '--cd', temp_dir.strip(),
            '--disable', 'shell_tool', '--disable', 'unified_exec', '--disable', 'multi_agent',
            '--disable', 'plugins', '--disable', 'apps', '--enable', 'skip_host_skill_discovery',
            '-c', 'approval_policy="never"', '-c', 'web_search="disabled"',
            '-c', 'forced_login_method="chatgpt"', '-c', 'model_reasoning_effort="medium"',
            '-m', 'gpt-6.2-sol', '-']
    result = subprocess.run(args, input=prompt.encode(), env=env, capture_output=True, timeout=205)
    if result.returncode:
        # Inspect only the diagnostic suffix, never return contract text or CLI logs to callers.
        tail = result.stderr.lower().split(b'\n')[-5:]
        if any(b'usage limit' in line or b'rate limit' in line or b'429' in line for line in tail):
            raise BlockingIOError('Codex rate limit')
        raise RuntimeError('Codex execution failed')
    value = json.loads(result.stdout.decode('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('Expected JSON object')
    return value
COMMAND = r'''
[Console]::InputEncoding=New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
$ErrorActionPreference='Stop'
$body=[Console]::In.ReadToEnd()
try {
    $r=Invoke-WebRequest -UseBasicParsing -Uri http://127.0.0.1:11434/api/chat -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 300
    [Console]::Out.Write($r.Content)
} catch {
    $detail=$_.ErrorDetails.Message
    if (-not $detail -and $_.Exception.Response) {
        $reader=New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        try { $detail=$reader.ReadToEnd() } finally { $reader.Dispose() }
    }
    if (($detail | ConvertFrom-Json).error -eq 'prediction aborted, token repeat limit reached') {
        [Console]::Out.Write('{"done_reason":"repeat_limit"}')
    } else { exit 1 }
}
'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Contract text and authorization never go to logs.

    def do_POST(self):
        if self.path not in ('/api/chat', '/codex/analyze'):
            self.send_error(404); return
        if not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + TOKEN):
            self.send_error(403); return
        length = int(self.headers.get('Content-Length', 0))
        if not 0 < length <= 20 * 1024 * 1024:
            self.send_error(413); return
        if self.path == '/codex/analyze':
            if length > 256 * 1024:
                self.send_error(413); return
            if not CODEX_SLOTS.acquire(blocking=False):
                self.send_error(429); return
            try:
                response = codex_analysis(json.loads(self.rfile.read(length)))
                output = json.dumps(response, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(output)))
                self.end_headers()
                self.wfile.write(output)
            except BlockingIOError:
                self.send_error(429, 'Codex rate limit')
            except Exception:
                self.send_error(502, 'Codex subscription request failed')
            finally:
                CODEX_SLOTS.release()
            return
        try:
            body = self.rfile.read(length)
            data = json.loads(body)
            if data.get('model') != 'mall-contract-qwen9b:latest' or data.get('stream') is not False:
                raise ValueError('Unsupported model or streaming request')
            env = os.environ.copy()
            result = subprocess.run([PS, '-NoProfile', '-NonInteractive', '-Command', COMMAND],
                                    input=body, capture_output=True, timeout=320, env=env)
            if result.returncode:
                raise RuntimeError('Windows Ollama call failed; check Ollama is running')
            response = json.loads(result.stdout.decode('utf-8-sig'))
            output = json.dumps(response, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(output)))
            self.end_headers(); self.wfile.write(output)
        except Exception:
            self.send_error(502, 'Local Ollama unavailable or request failed')

if __name__ == '__main__':
    # Docker bridge only, not the LAN interface. Token required for every request.
    address = ip_address(os.environ.get('MALL_BRIDGE_BIND', '127.0.0.1'))
    if address.version != 4 or address.is_unspecified or not address.is_private:
        raise ValueError('Set an explicit local IPv4 address for the isolated ERP bridge')
    ThreadingHTTPServer((str(address), int(os.environ.get('MALL_BRIDGE_PORT', '11435'))), Handler).serve_forever()
