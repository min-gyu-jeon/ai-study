"""Run only fixed checks against a temporary copy. Never fall back to host execution."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from automation import projects, webpreview
from agents import control


OCR_ROOT = Path(__file__).resolve().parents[1]/'.ocr-venv'
OCR_SITE = OCR_ROOT/'lib/python3.12/site-packages'
OCR_MODELS = OCR_ROOT/'weights/model'


def ocr_ready():
    return all(p.is_file() for p in (OCR_SITE/'PIL/__init__.py',OCR_SITE/'easyocr/__init__.py',
                                    OCR_MODELS/'craft_mlt_25k.pth',OCR_MODELS/'korean_g2.pth'))


def run(project, kind, drafts=(), *, source_root=None,dependency_root=None, runtime=None):
    files=projects.catalog().get(project) if source_root is None else [str(p.relative_to(source_root)) for p in source_root.rglob("*") if p.is_file()]
    if not files or kind not in ('python','build','preview'):
        raise ValueError('프로젝트와 검사 종류를 선택하세요.')
    root=projects.ROOT/project if source_root is None else source_root
    py=Path(sys.executable).resolve()
    node=shutil.which('node')
    if not node:
        node=next(iter(sorted((Path.home()/'.nvm/versions/node').glob('v22*/bin/node'),reverse=True)),None)
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)/'source'
        work.mkdir()
        budget=32_000_000
        for name in files+['package.json','frontend/package.json','tsconfig.json','frontend/tsconfig.json']:
            src=root/name
            if not src.is_file() or src.resolve()!=src or src.stat().st_nlink!=1 or name.endswith('.ipynb'):
                continue
            budget-=src.stat().st_size
            if budget<0:
                raise ValueError('검사용 소스가 32MB를 넘습니다.')
            (work/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,work/name)
        for item in drafts:
            target=item['target']
            if target['project']!=project:
                raise ValueError('프로젝트 불일치')
            if target.get('create'):
                projects.new_target(project,target['file'])
            else:
                projects.load(target)
            dest=work/target['file']
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(item['draft'])
        args=['prlimit','--nproc=2048','--cpu=55','--fsize=33554432','--as=17179869184','--',
              'bwrap','--die-with-parent','--unshare-all','--new-session','--cap-drop','ALL',
              '--ro-bind','/usr','/usr','--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64',
              '--symlink','usr/bin','/bin','--dev','/dev','--proc','/proc','--tmpfs','/tmp',
              '--bind',str(work),'/work','--setenv','HOME','/tmp','--setenv','PATH','/usr/bin']
        if kind=='python':
            if ocr_ready() and (work/'requirements.txt').is_file() and 'easyocr' in (work/'requirements.txt').read_text(errors='replace').lower():
                args+=['--ro-bind',str(OCR_SITE),'/ocr','--setenv','PYTHONPATH','/ocr',
                       '--ro-bind',str(OCR_MODELS),'/tmp/.EasyOCR/model',
                       '--setenv','OMP_NUM_THREADS','2','--setenv','OPENBLAS_NUM_THREADS','1']
            args+=['--ro-bind',str(py.parents[1]),'/python','--ro-bind',sys.prefix,'/venv',
                   '--chdir','/work','/python/bin/'+py.name,'-B','-c',
                   "import sys,site,unittest;site.addsitedir('/venv/lib/python3.12/site-packages');unittest.main(module=None,argv=['test','discover','-s','"+('tests' if (work/'tests').is_dir() else '.')+"','-v'])"]
            if runtime:
                entry, mode, spec = runtime
                args[-1:] = [Path(__file__).with_name('probe.py').read_text(),entry,mode]
                if mode == 'web':
                    script = Path(__file__).resolve().parents[1]/'frontend/office-check.mjs'
                    args = [webpreview.node(),str(script),json.dumps(spec),*args]
        else:
            folder='frontend' if (work/'frontend/package.json').is_file() else '.'
            deps=(dependency_root or root)/folder/'node_modules'
            if not node or deps.resolve()!=deps or not (deps/'vite/bin/vite.js').is_file():
                raise ValueError('Node와 설치된 Vite가 필요합니다.')
            args+=['--ro-bind',str(node),'/node','--ro-bind',str(deps),'/work/'+folder+'/node_modules',
                   '--chdir','/work/'+folder,'/node','--disable-wasm-trap-handler','--max-old-space-size=768','node_modules/vite/bin/vite.js','build','--configLoader','runner']
            if kind=='preview':
                args=args[:-4]+['--input-type=module','-e',webpreview.BUILD]
        try:
            with tempfile.TemporaryFile() as out:
                result=control.run(args,stdout=out,stderr=subprocess.STDOUT,timeout=65,env={'PATH':'/usr/bin:/bin','HOME':tmp})
                out.seek(max(0,out.tell()-5000))
                log=out.read().decode(errors='replace')
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise ValueError('격리 환경이 없거나 65초가 지났습니다.') from exc
        if kind=='preview' and result.returncode==0:
            return dict(ok=True,log=log,kind=kind,html=webpreview.page(work/folder/'.studio-view'))
        return dict(ok=result.returncode==0 and 'Ran 0 tests' not in log,log=log,kind=kind)
