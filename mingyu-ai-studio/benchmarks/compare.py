"""Compare local OpenAI servers. No generated code is executed."""
import ast, json, sys, time, urllib.request


prompts = [
    'Python으로 빈 리스트는 0, 아니면 최댓값과 최솟값 차이를 반환하는 spread(xs)와 assert 예제 3개를 작성하세요. 코드만 출력.',
    'Python으로 중복을 제거하고 순서를 유지하는 unique(xs)와 assert 예제 3개를 작성하세요. 코드만 출력.',
    'Python으로 0이면 빈 리스트, 양수 n이면 첫 n개 피보나치 수를 반환하는 fib(n)과 assert 예제 3개를 작성하세요. 코드만 출력.'
]
def run(port,prompt):
    payload=dict(model='qwen4:35b-a3b-q4_K_M',messages=[dict(role='user',content=prompt)],max_tokens=384,
        temperature=0,chat_template_kwargs={'enable_thinking':False},
        response_format=dict(type='json_schema',json_schema=dict(name='file_draft',strict=True,
        schema=dict(type='object',properties=dict(content=dict(type='string')),required=['content'],additionalProperties=False))))
    start=time.monotonic()
    req=urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions',json.dumps(payload).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=120) as res:
        data=json.load(res)
    elapsed=time.monotonic()-start
    ok=False
    try:
        code=json.loads(data['choices'][0]['message']['content'])['content']
        tree=ast.parse(code)
        ok=any(isinstance(x,ast.FunctionDef) and x.name+'(' in prompt for x in tree.body) and sum(isinstance(x,ast.Assert) for x in ast.walk(tree))>=3
    except (ValueError,KeyError,SyntaxError,TypeError):
        pass
    tokens=data['usage']['completion_tokens']
    return dict(port=port,seconds=round(elapsed,3),tokens=tokens,tps=round(tokens/elapsed,2),structure=ok)

if __name__ == "__main__":
    ports = sys.argv[1:] or ['11442','11446']
    if "--pairs" in ports:
        import concurrent.futures
        ports.remove('--pairs')
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for p in ports:
                run(p,prompts[0])
            for i in range(6):
                for p in (ports if i%2==0 else ports[::-1]):
                    start=time.monotonic()
                    results=list(pool.map(run,[p,p],[prompts[i%3],prompts[(i+1)%3]]))
                    print(json.dumps(dict(case=i,port=p,seconds=round(time.monotonic()-start,3),results=results)),flush=True)
        sys.exit()
    if "--long" in ports:
        ports.remove("--long")
        prompts=[p+" 함수와 assert는 최상위에 정의하고, 한글 설명 없이 추가로 경계값 검증 assert문 8개를 작성하세요." for p in prompts]
    for p in ports:
        run(p,prompts[0])
    for i,prompt in enumerate(prompts*2):
        for p in (ports if i%2==0 else ports[::-1]):
            print(json.dumps(dict(case=i,**run(p,prompt))),flush=True)
