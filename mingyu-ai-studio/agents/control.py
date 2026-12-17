"""Interrupt the running job's local processes and HTTP response streams."""
import contextlib
import os
import signal
import socket
import subprocess
import threading

state=threading.local()
guard=threading.RLock()
handles={}
cancelled=set()
active_keys=set()


def checkpoint():
    with guard:
        if getattr(state, 'key', None) in cancelled:
            raise RuntimeError('사용자 취소')


@contextlib.contextmanager
def active(key):
    state.key=key
    with guard:
        active_keys.add(key)
    try:
        yield
    finally:
        with guard:
            cancelled.discard(key)
            active_keys.discard(key)
        state.key=None


@contextlib.contextmanager
def interruptible(abort):
    key=getattr(state,'key',None)
    if key:
        with guard:
            handles[key]=abort
            if key in cancelled:
                abort()
    try:
        yield
    finally:
        if key:
            with guard:
                handles.pop(key,None)


def stop(key):
    with guard:
        if key in active_keys:
            cancelled.add(key)
        if key in handles:
            with contextlib.suppress(OSError):
                handles[key]()


def run(cmd,**kw):
    if not getattr(state,'key',None):
        return subprocess.run(cmd,**kw)
    timeout=kw.pop('timeout')
    data=kw.pop('input',None)
    if data is not None:
        kw['stdin']=subprocess.PIPE
    if kw.pop('capture_output',False):
        kw.update(stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    with subprocess.Popen(cmd,start_new_session=True,**kw) as proc:
        def kill():
            if proc.poll() is None:
                os.killpg(proc.pid,signal.SIGKILL)
        with interruptible(kill):
            try:
                out,err=proc.communicate(data,timeout=timeout)
            except subprocess.TimeoutExpired:
                kill()
                proc.wait()
                raise
        return subprocess.CompletedProcess(cmd,proc.returncode,out,err)


@contextlib.contextmanager
def local_request(request):
    """Register the loopback socket before waiting for the first generated token."""
    import http.client
    import urllib.request
    import urllib.parse
    if not getattr(state,'key',None):
        with urllib.request.urlopen(request,timeout=480) as response:
            yield response
        return
    url=urllib.parse.urlsplit(request.full_url)
    conn=http.client.HTTPConnection(url.hostname,url.port,timeout=5)
    try:
        conn.connect()
        sock=conn.sock
        sock.settimeout(480)
        with interruptible(lambda:sock.shutdown(socket.SHUT_RDWR)):
            conn.request('POST',url.path,request.data,dict(request.header_items()))
            with conn.getresponse() as response:
                if response.status!=200:
                    detail=response.read(400).decode(errors='replace')
                    raise OSError(f'HTTP {response.status} {detail}')
                yield response
    finally:
        conn.close()
