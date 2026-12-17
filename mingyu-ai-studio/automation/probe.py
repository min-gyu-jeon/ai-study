"""Executed only inside the disposable, network-isolated checks sandbox."""
import base64
import http.client
import json
import subprocess
import sys
import tempfile
import time

entry, mode = sys.argv[1:]
command = [sys.executable, '-B', '-c',
           "import site,runpy,sys;site.addsitedir('/venv/lib/python3.12/site-packages');"
           "sys.argv.pop(0);runpy.run_path(sys.argv[0],run_name='__main__')", entry]


def emit(**data):
    print(json.dumps(data), flush=True)


with tempfile.TemporaryFile() as log:
    proc = subprocess.Popen(command + (['--help'] if mode == 'cli' else []),
                            stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try:
        if mode == 'cli':
            sys.exit(proc.wait(timeout=10))
        for attempt in range(100):
            if proc.poll() is not None:
                break
            with open('/proc/net/tcp') as table:
                ports = [int(row.split()[1].split(':')[1], 16)
                         for row in list(table)[1:] if row.split()[3] == '0A']
            if ports:
                break
            time.sleep(.1)
        else:
            raise RuntimeError('서버 시작 시간 초과')
        if proc.poll() is not None:
            raise RuntimeError('서버가 요청 전에 종료됨')
        emit(ready=True)
        for line in sys.stdin:
            req = json.loads(line)
            conn = http.client.HTTPConnection('127.0.0.1', ports[0], timeout=35 if req["path"].startswith("/api/recognize") else 8)
            try:
                conn.request(req['method'], req['path'], base64.b64decode(req['body']),
                             {'Content-Type': req['type']})
                response = conn.getresponse()
                body = response.read(2000001)
                if len(body) > 2000000:
                    raise ValueError('응답 2MB 초과')
                emit(status=response.status, type=response.getheader('content-type', '')[:200],
                     body=base64.b64encode(body).decode())
            except (OSError, http.client.HTTPException, ValueError) as exc:
                emit(error=str(exc)[:300])
            finally:
                conn.close()
    finally:
        proc.kill()
        proc.wait()
        log.seek(max(0, log.tell()-900))
        print(log.read(900).decode(errors='replace'), file=sys.stderr)
