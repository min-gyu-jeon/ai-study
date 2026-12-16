"""Static local dependencies only. Never import or execute generated code."""
import ast
import json
import posixpath
import re
import sys
from pathlib import Path
from automation import projects


def extension_sources(project,names):
    root=projects.ROOT/project
    result={}
    if not projects.visible(root) or root.resolve()!=root:
        raise ValueError('원본 프로젝트 경로를 확인하세요.')
    configs={'AGENTS.md','package.json','tsconfig.json','frontend/package.json','frontend/tsconfig.json','frontend/src/role-results.json'}
    budget=4_000_000
    for name in sorted(set(names)|configs):
        if not re.fullmatch(r'[\w-]+(?:/[\w-]+)*\.(py|jsx?|tsx?|css|html)',name) and name not in configs:
            continue
        if any(part in projects.SKIP or part.startswith('.') for part in Path(name).parts):
            continue
        path=root/name
        if path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1:
            continue
        budget-=path.stat().st_size
        if budget<0 or len(result)>=200:
            raise ValueError('확장 원본이 4MB 또는 200개를 초과했습니다. 기존 프로젝트 수정으로 진행하세요.')
        result[name]=path.read_text(encoding='utf8')
    return result


def external(source,known):
    """Top-level imports that are neither standard library nor part of the project."""
    local={part for path in known for part in (Path(path).parts[0].removesuffix('.py'),Path(path).stem)}
    names=set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,ast.Import):
            names.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node,ast.ImportFrom) and not node.level and node.module:
            names.add(node.module.split('.')[0])
    return sorted(names-local-set(sys.stdlib_module_names))


def signature(node):
    prefix='async def' if isinstance(node,ast.AsyncFunctionDef) else 'def'
    returns=' -> '+ast.unparse(node.returns) if node.returns else ''
    return f'{prefix} {node.name}({ast.unparse(node.args)}){returns}'


def outline(name,source,limit=1200):
    """Interfaces other files rely on, so truncated bodies never hide a signature."""
    lines=[]
    if name.endswith('.py'):
        try:
            tree=ast.parse(source)
        except SyntaxError:
            return source[:limit]
        for node in tree.body:
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                lines.append(signature(node))
            elif isinstance(node,ast.ClassDef):
                bases=', '.join(ast.unparse(b) for b in node.bases)
                lines.append(f'class {node.name}({bases})' if bases else f'class {node.name}')
                for item in node.body:
                    if isinstance(item,(ast.FunctionDef,ast.AsyncFunctionDef)):
                        lines.append('  '+signature(item))
                    elif isinstance(item,(ast.Assign,ast.AnnAssign)):
                        lines.append('  '+ast.unparse(item)[:100])
            elif isinstance(node,(ast.Assign,ast.AnnAssign)):
                lines.append(ast.unparse(node)[:100])
    elif name.endswith(('.js','.jsx','.ts','.tsx')):
        lines=[line.strip()[:140] for line in source.splitlines()
               if re.match(r'\s*(?:export\b|(?:async\s+)?function\b|class\s)',line) or 'getElementById' in line or 'querySelector' in line]
    elif name.endswith('.html'):
        lines=[m[:140] for m in re.findall(r'<[^>]*\b(?:id|class|src|href)=[^>]*>',source)]
    return '\n'.join(lines)[:limit] or source[:limit]


def weight(value):
    """Rough token count. Deliberately high so a request stays inside the context window."""
    text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
    wide=sum(not c.isascii() for c in text)
    return int((len(text)-wide)/3+wide*0.9)


def related(name,drafts,direct,budget):
    """Full text for direct dependencies while the budget lasts, interfaces for the rest."""
    result={}
    for path in sorted(drafts,key=lambda p:p not in direct):
        if path==name:
            continue
        source=drafts[path]
        if path not in direct or weight(source)>budget:
            source=outline(path,source)
        cost=weight(source)
        if cost>budget:
            continue
        budget-=cost
        result[path]=source
    return result


def classes(sources):
    """Class name -> (file, known attribute names, base names). Unparsable files are skipped."""
    found={}
    for name,source in sources.items():
        if not name.endswith('.py'):
            continue
        try:
            tree=ast.parse(source)
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node,ast.ClassDef):
                continue
            names=set()
            for item in ast.walk(node):
                if isinstance(item,(ast.FunctionDef,ast.AsyncFunctionDef)) and item in node.body:
                    names.add(item.name)
                elif isinstance(item,(ast.Assign,ast.AnnAssign)):
                    for target in (item.targets if isinstance(item,ast.Assign) else [item.target]):
                        if isinstance(target,ast.Name) and any(target is getattr(x,'target',None) or target in getattr(x,'targets',[]) for x in node.body):
                            names.add(target.id)
                        elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self':
                            names.add(target.attr)
            bases=[b.id if isinstance(b,ast.Name) else b.attr if isinstance(b,ast.Attribute) else '?' for b in node.bases]
            found.setdefault(node.name,[]).append((name,names,bases,any(isinstance(k,ast.keyword) for k in node.keywords)))
    return {k:v[0] for k,v in found.items() if len(v)==1}


def members(cls,known,seen=()):
    """All attribute names, or None when a base or metaclass cannot be checked."""
    if cls not in known or cls in seen:
        return None
    file,names,bases,meta=known[cls]
    if meta or '__getattr__' in names or '__getattribute__' in names:
        return None
    result=set(names)
    for base in bases:
        if base=='object':
            continue
        inherited=members(base,known,(*seen,cls))
        if inherited is None:
            return None
        result|=inherited
    return result


def interfaces(sources,editable=()):
    """Methods called on project classes that the class does not define. Never runs code."""
    known=classes(sources)
    missing={}
    for caller,source in sources.items():
        if not caller.endswith('.py'):
            continue
        try:
            tree=ast.parse(source)
        except SyntaxError:
            continue
        def created(value):
            if isinstance(value,ast.Call):
                f=value.func
                name=f.id if isinstance(f,ast.Name) else f.attr if isinstance(f,ast.Attribute) else None
                return name if name in known else None
        for scope in [n for n in ast.walk(tree) if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef,ast.Module))]:
            if isinstance(scope,(ast.FunctionDef,ast.AsyncFunctionDef)) and any(scope in getattr(c,'body',[]) for c in ast.walk(tree) if isinstance(c,ast.ClassDef)):
                continue
            nodes=list(ast.walk(scope))
            types={}
            for node in nodes:
                if isinstance(node,(ast.Assign,ast.AnnAssign)) and node.value is not None:
                    for target in (node.targets if isinstance(node,ast.Assign) else [node.target]):
                        key=ast.unparse(target) if isinstance(target,(ast.Name,ast.Attribute)) else None
                        if key:
                            types.setdefault(key,set()).add(created(node.value))
            for node in nodes:
                if not (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)):
                    continue
                key=ast.unparse(node.func.value)
                kinds=types.get(key,set())
                if len(kinds)!=1 or None in kinds:
                    continue
                cls=next(iter(kinds))
                names=members(cls,known)
                if names is None or node.func.attr in names:
                    continue
                entry=missing.setdefault(cls,dict(file=known[cls][0],methods=set(),calls=set()))
                entry['methods'].add(node.func.attr)
                entry['calls'].add(f'{caller} {node.lineno}행')
    problems={}
    for cls,entry in missing.items():
        target=entry['file'] if not editable or entry['file'] in editable else next(iter(sorted(entry['calls']))).split()[0]
        message=(f"{entry['file']} · {cls}에 없는 메서드 {', '.join(sorted(entry['methods']))} "
                 f"({', '.join(sorted(entry['calls'])[:4])}에서 호출). 호출하는 쪽에 맞춰 {cls}에 구현하세요.")
        problems[target]=(problems[target]+'\n' if target in problems else '')+message
    return problems


def defining(log,sources):
    """Files that define the class or module named in an attribute or import error."""
    names=[]
    for cls in re.findall(r"'(\w+)' object has no attribute",log):
        names+=[v[0] for k,v in classes(sources).items() if k==cls]
    for symbol,module in re.findall(r"cannot import name '(\w+)' from '([\w.]+)'",log):
        names+=[p for p in sources if p.removesuffix('.py').replace('/','.') in (module,module+'.__init__')]
    for module in re.findall(r"No module named '([\w.]+)'",log):
        names+=[p for p in sources if p.removesuffix('.py').replace('/','.').startswith(module)]
    return list(dict.fromkeys(names))


def diagnose(drafts,existing=()):
    known=set(existing)|set(drafts)
    problems={}
    for name,item in drafts.items():
        source=item['draft']
        if name.endswith('.py'):
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node,ast.ImportFrom) or node.level or not node.module:
                    continue
                module=node.module.replace('.','/')
                if not any(p.startswith(module.split('/')[0]+'/') for p in known):
                    continue
                path=module+'.py'
                if path not in known:
                    if not any(p.startswith(module+'/') for p in known):
                        problems[name]=f'{name}에서 참조한 {path} 누락'
                    continue
                if path not in drafts:
                    continue
                tree=ast.parse(drafts[path]['draft'])
                public={n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
                if any(isinstance(n,(ast.ImportFrom,ast.Assign,ast.AnnAssign,ast.If,ast.Try)) for n in tree.body):
                    continue
                for alias in node.names:
                    if alias.name!='*' and alias.name not in public:
                        problems[path]=f'{name}에서 요청한 {path}의 {alias.name} 정의 확인'
        elif name.endswith(('.jsx','.tsx','.ts','.js')):
            for ref in re.findall(r"""(?m)^\s*import\s+(?:[^;\n]*?\s+from\s*)?['"](\.[^'"]+)['"]""",source):
                path=posixpath.normpath(posixpath.join(posixpath.dirname(name),ref))
                if Path(path).suffix not in ('','.js','.ts','.jsx','.tsx','.css'):
                    continue
                if not any(path+s in known for s in ('','.js','.ts','.jsx','.tsx','/index.js','/index.jsx','/index.ts','/index.tsx')):
                    problems[name]=f'{name}에서 참조한 {ref} 누락'
    return problems
