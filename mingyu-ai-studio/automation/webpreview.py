"""Package the isolated Vite output as a network-restricted opaque iframe."""
import base64
import re
from pathlib import Path

BUILD="""import {build} from 'vite';
await build({configLoader:'runner',base:'./',build:{outDir:'.studio-view',assetsInlineLimit:2000000,
cssCodeSplit:false,rollupOptions:{output:{inlineDynamicImports:true}}}})"""


def page(directory,fallback=None):
    if directory.resolve()!=directory:
        raise ValueError('미리보기 경로가 올바르지 않습니다.')
    budget=9_000_000
    def read(name):
        nonlocal budget
        from automation.projects import SKIP
        rel=Path(name.removeprefix('./').lstrip('/'))
        if any(x.startswith('.') or x in SKIP or x.lower() in ('secrets.js','credentials.js') for x in rel.parts):
            raise ValueError('허용되지 않은 리소스 경로')
        base=directory
        if fallback and not (directory/rel).exists():
            base=fallback
        path=base/rel
        if path.resolve()!=path or not path.is_relative_to(base) or not path.is_file() or path.stat().st_nlink!=1:
            raise ValueError('미리보기에 필요한 로컬 리소스를 찾지 못했습니다. '+str(rel))
        budget-=path.stat().st_size
        if budget<0:
            raise ValueError('미리보기 용량이 9MB를 넘었습니다.')
        return path.read_bytes()
    def inline(match):
        attr,ref=match.groups()
        if ref.startswith(('http:', 'https:', 'data:', '//','#')):
            return match[0]
        file=ref.split('?')[0]
        mime={'.css':'text/css','.js':'text/javascript','.mjs':'text/javascript','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg'}.get(Path(file).suffix)
        if not mime:
            return match[0]
        return f'{attr}="data:{mime};base64,'+base64.b64encode(read(file)).decode()+'"'
    text=read('index.html').decode()
    text=re.sub(r"""\b(src|href)=["']([^"']+)["']""",inline,text)
    text=re.sub(r'(?i)<!doctype[^>]*>','',text)
    return """<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' data:; style-src 'unsafe-inline' data:; img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'"><script>
window.__studioPreview=true;
const sendPreviewError=value=>parent.postMessage({studioError:String(value).slice(0,450)},'*');
window.addEventListener('error',e=>sendPreviewError(e.message||'리소스 로딩 실패'),true);
window.addEventListener('unhandledrejection',e=>sendPreviewError(e.reason));
window.addEventListener('click',e=>{if(e.target.closest?.('a[href]'))e.preventDefault()},true);
for(const key of ['localStorage','sessionStorage']){
 const cache=new Map();
 Object.defineProperty(window,key,{value:{getItem:k=>cache.get(k)??null,setItem:(k,v)=>cache.set(k,String(v)),removeItem:k=>cache.delete(k),clear:()=>cache.clear()}});
}
</script>""" +text


def node():
    import shutil
    return shutil.which('node') or str(next(iter(sorted((Path.home()/'.nvm/versions/node').glob('v22*/bin/node'),reverse=True)),'node'))


def browser(html,steps=None):
    from agents import control
    import subprocess,json
    try:
        result=control.run([node(),str(Path(__file__).resolve().parents[1]/'frontend/verify.mjs')],
                           input=json.dumps(dict(html=html,steps=steps or [])),text=True,capture_output=True,timeout=60)
        if result.returncode:
            raise RuntimeError('Chrome 실행 환경을 확인하세요. '+result.stderr[:320])
        return json.loads(result.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError) as exc:
        raise RuntimeError('Playwright 실행 실패 · '+str(exc)) from exc
