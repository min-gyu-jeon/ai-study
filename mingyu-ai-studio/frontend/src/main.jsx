import React,{useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {Boxes,Armchair,FolderOpen,History,Users,SlidersHorizontal,ArrowUp,ChevronsUpDown,ChevronRight,PanelLeft,Plus,FileCode2,ArrowLeft,Check,Monitor,RotateCcw,ChevronDown,SquareTerminal,Clock3,Sun,Moon,Menu,X,MessagesSquare} from 'lucide-react'
import {scene,palette} from '../../office/room'
import './style.css'

const base='http://127.0.0.1:8000'
async function api(path,body){
 const res=await fetch(base+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
 const data=await res.json()
 if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'요청 내용을 확인하세요.')
 return data
}
const nav=[['AI 오피스',Armchair],['프로젝트',FolderOpen],['작업 기록',History],['직원 관리',Users],['설정',SlidersHorizontal]]
const modes=['질문','디자인','코드 검토','수정안']
function Room({active,focus,inspect,night}){
 const ref=useRef()
 useEffect(()=>scene(ref.current,active,focus,night),[active,focus,night])
 return <canvas style={{cursor:'pointer'}} onClick={e=>{const rect=e.currentTarget.getBoundingClientRect();const n=Math.min(5,Math.floor(6*(e.clientX-rect.left)/rect.width));inspect(focus===n?null:n)}} ref={ref} width="540" height="142" aria-label="여섯 명의 AI 직원이 일하는 픽셀 사무실"/>
}
function App(){
 const [theme,setTheme]=useState(()=>localStorage.getItem('studioTheme')||'system')
 const [systemDark,setSystemDark]=useState(()=>matchMedia('(prefers-color-scheme: dark)').matches)
 const night=theme==='system'?systemDark:theme==='dark'
 useEffect(()=>{
  const media=matchMedia('(prefers-color-scheme: dark)')
  const update=()=>setSystemDark(media.matches)
  media.addEventListener('change',update)
  return ()=>media.removeEventListener('change',update)
 },[])
 useEffect(()=>{
  document.documentElement.dataset.theme=night?'dark':'light'
  localStorage.setItem('studioTheme',theme)
 },[theme,night])
 const [page,setPage]=useState(0),[studio,setStudio]=useState({projects:{},models:[],staff:[]}),[jobs,setJobs]=useState([]),[key,select]=useState(''),[job,setJob]=useState(null)
 const [project,choose]=useState(''),[mode,setMode]=useState('질문'),[title,type]=useState(''),[auto,toggle]=useState(false),[models,setModels]=useState([]),[error,fail]=useState(''),[focus,inspect]=useState(null),[busy,wait]=useState(false),[menu,show]=useState(false)
 const input=useRef()
 const running=jobs.find(j=>j.state==='진행 중'),active=running?.role
 function refresh(){
  api('/studio').then(s=>{
   setStudio(s)
   setModels(prev=>s.staff.map((entry,i)=>i===5?'Codex':prev[i]||localStorage.getItem('studio.q4.staff.'+i)||entry[2]))
  }).catch(e=>fail(e.message))
 }
 useEffect(()=>{refresh();const id=setInterval(refresh,30000);return ()=>clearInterval(id)},[])
 useEffect(()=>{
  let done=false,timer
  async function sync(){
   try{
    const list=await api('/jobs')
    if(!done)setJobs(list)
    if(key){
     const detail=await api('/jobs/'+key)
     if(!done)setJob(detail)
    }
   }catch(e){if(!done)fail('서버 연결을 확인하세요.')}
   if(!done)timer=setTimeout(sync,2000)
  }
  sync()
  return ()=>{done=true;clearTimeout(timer)}
 },[key])
 function go(i){setPage(i);select('');setJob(null);inspect(null);show(false);fail('');window.scrollTo(0,0)}
 function open(id){go(2);select(id)}
 function newJob(p=project){go(0);choose(p);toggle(false);setTimeout(()=>input.current?.focus(),50)}
 async function submit(){
  if(!title.trim()||busy||running)return
  wait(true);fail('')
  try{
   const j=await api('/jobs',{title,mode,project,models,auto:mode==='수정안'&&auto})
   setJobs([j,...jobs]);type('');toggle(false);open(j.id)
  }catch(e){fail(e.message)}finally{wait(false)}
 }
 async function change(action){
  wait(true);fail('')
  try{setJob(await api('/jobs/'+key+'/'+action,{}));setJobs(await api('/jobs'))}catch(e){fail(e.message)}finally{wait(false)}
 }
 const list=rows=><div className="list">{rows.length?rows.map(j=><button key={j.id} onClick={()=>open(j.id)}><SquareTerminal/><span className="grow">{j.title}<small>{j.project||'일반'} · {j.mode} · {new Date(j.time*1000).toLocaleString('ko-KR')}</small></span><em className={j.state==='오류'?'red':''}>{j.state}</em><ChevronRight/></button>):<div className="empty"><Clock3/>첫 요청을 보내면 작업 과정과 결과가 여기에 기록됩니다.</div>}</div>
 const staff=(i)=>{const s=studio.staff[i];return s&&<div className="person" key={i}>
 <i style={{background:palette[i]}}/><div className="grow"><b>{s[0]} · {s[1]}</b><small>{s[3]}</small></div>
 {i===5?<em>Codex · {studio.codex?'로그인됨':'로그인 필요'}</em>:<select aria-label={s[1]+' 모델'} value={models[i]||''} onChange={e=>{const next=[...models];next[i]=e.target.value;localStorage.setItem('studio.q4.staff.'+i,next[i]);setModels(next)}}>
 {[...new Set([models[i],...studio.models])].map(m=><option key={m} value={m}>{m===studio.qwen4?'Qwen4 35B-A3B · GPU':m}{studio.models.includes(m)?'':' (연결 확인)'}</option>)}</select>}</div>}
 const office=<section className="office">
 <Room night={night} inspect={inspect} active={active} focus={focus}/>
 <div className="staff">{studio.staff.map(([name,role],i)=><button key={name} aria-pressed={focus===i} onClick={()=>inspect(focus===i?null:i)}><i style={{background:palette[i]}}/>{name}<small>{active===i?'작업 중':role}</small></button>)}</div>
 {focus!==null&&staff(focus)}
 </section>
 const online=studio.codex
 return <>
 {menu&&<button className="shade" aria-label="메뉴 닫기" onClick={()=>show(false)}/>}
 <aside className={menu?'show':''}>
 <div className="brand"><span><Boxes size={25}/></span>Mingyu <strong>Studio</strong></div>
 <button className="new" onClick={()=>{type('');newJob()}}><Plus/>새 작업</button>
 <label>워크스페이스</label>
 {nav.map(([name,Icon],i)=><button key={name} className={page===i?'selected':''} onClick={()=>go(i)}><Icon/>{name}{i===2&&jobs.length>0&&<small>{jobs.length}</small>}</button>)}
 <hr/><label>프로젝트</label>
 {Object.keys(studio.projects).slice(0,7).map((name,i)=><button key={name} onClick={()=>newJob(name)}><i style={{background:palette[(i+2)%5]}}/><span className="cut">{name}</span></button>)}
 <div className="bottom"><Monitor/><div>로컬 워크스페이스<small>Studio 2.0 · Beta</small></div></div>
 </aside>
 <main><header><button aria-label="메뉴" onClick={()=>show(true)}><Menu/></button><span>워크스페이스</span><ChevronRight/>{nav[page][0]}<div className="spacer"/><button className="theme" aria-label={night?'라이트 모드':'다크 모드'} title={night?'라이트 모드':'다크 모드'} onClick={()=>setTheme(night?'light':'dark')}>{night?<Sun/>:<Moon/>}</button><button onClick={()=>go(4)}><i className={online?'dot':'offline'}/>{online?'Codex 총괄':'로그인 확인'}</button><div className="avatar">M</div></header>
 <article>
 {error&&<div className="error">{error}<button onClick={()=>fail('')}><X/></button></div>}
 {!key&&<div className="heading"><h1>{nav[page][0]}</h1>{page===0&&<span><Sun/>{new Date().toLocaleDateString('ko-KR',{month:'long',day:'numeric',weekday:'long'})}</span>}</div>}
 {page===0&&<>
 {office}
 {studio.qwen4&&!studio.qwenReady&&<p className="red">Qwen4 서버 연결을 확인하세요. <button onClick={refresh}>다시 확인</button></p>}
 {running&&<button className="progress" onClick={()=>open(running.id)}><i className="dot"/>{studio.staff[active]?.[0]} 작업 중 · {running.title.slice(0,42)}<ChevronRight/></button>}
 <div className="composer">
 <div className="tabs">{modes.map(m=><button key={m} className={m===mode?'on':''} onClick={()=>{setMode(m);toggle(false)}}>{m}</button>)}</div>
 <textarea ref={input} maxLength={3000} value={title} placeholder={mode==='수정안'?'어느 부분을 어떻게 수정할까요?':'팀에 어떤 작업을 맡길까요?'} onChange={e=>type(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit()}}}/>
 <div className="controls"><div className="pick"><FolderOpen/><select aria-label="프로젝트 선택" value={project} onChange={e=>{choose(e.target.value);toggle(false)}}><option value="">프로젝트 선택</option>{Object.keys(studio.projects).map(p=><option key={p}>{p}</option>)}</select><ChevronDown/></div>
 {mode==='수정안'&&<label><input type="checkbox" checked={auto} onChange={e=>toggle(e.target.checked)}/>이번만 자동 저장</label>}
 <button className="send" disabled={!title.trim()||!!running||busy||!online||(mode==='수정안'&&!project)} onClick={submit} aria-label="작업 시작"><ArrowUp/></button></div>
 </div>
 <small className="privacy">하이브리드 고정 · 요청, 선택한 프로젝트의 코드 발췌와 직원 답변이 Codex에 전송됩니다.</small>
 {mode==='수정안'&&<p>{auto?'테오와 Codex가 모두 승인하면 별도 확인 없이 원본에 저장합니다.':'프로젝트를 선택하면 기획 → 개발 → 검토 후 변경 내용을 보여드립니다.'} Python 구문 검사와 백업을 지원합니다.</p>}
 <div className="sub"><h2>최근 작업</h2><button onClick={()=>go(2)}>전체 보기<ChevronRight/></button></div>{list(jobs.slice(0,3))}
 </>}
 {page===1&&<><p>프로젝트를 선택하면 요청에 관련된 소스 파일을 최대 3개 발췌합니다.</p><div className="cards">{Object.entries(studio.projects).map(([p,n])=><button key={p} onClick={()=>newJob(p)}><FolderOpen/><b>{p}</b><small>파일 {n}개 · 작업 {jobs.filter(j=>j.project===p).length}개</small></button>)}</div></>}
 {page===2&&!key&&list(jobs)}
 {key&&<><button className="back" onClick={()=>go(2)}><ArrowLeft/>작업 기록</button>
 {job?.id===key&&<>
 <h2 className="title">{job.title}</h2><p>{job.project||'일반'} · {job.mode} · {job.state}</p>
 {job.state==='진행 중'&&office}
  {job.final&&<section className="verdict"><b>민규 · Codex 최종 답변</b><pre>{job.final}</pre></section>}
 <div className="card">{job.files.length>0&&<p>참조 파일 · {job.files.join(', ')}</p>}
 {job.route.map((r,i)=>job.final&&i===job.route.length-1?null:<div key={r} className="step"><b>{studio.staff[r]?.[0]} · {studio.staff[r]?.[1]}</b><small>{job.models[r]} · {job.answers[i]?'완료':job.role===r&&i===job.answers.length?'작업 중':job.state==='진행 중'?'대기':'중단'}</small>
 {job.answers[i]&&(r===2?<details><summary>수정안 원문</summary><pre>{job.answers[i].text}</pre></details>:<pre>{job.answers[i].text}</pre>)}</div>)}
 {job.retry&&<p>수정안 재시도 · {job.retry}</p>}
 {job.checks?.map(check=><p key={check}>{check}</p>)}
 {job.notice&&<p>{job.notice}</p>}
 {job.error&&<p className="red">{job.error}</p>}
 {job.diffs?.map(d=><details open key={d.file}><summary>{d.file}</summary><pre>{d.lines.map((line,i)=><div key={i} className={line.startsWith('+')?'add':line.startsWith('-')?'del':''}>{line}</div>)}</pre></details>)}
 {job.state==='검토 대기'&&!job.approved&&<p>이전 버전의 수정안입니다. 다시 요청해 총괄 검토를 받으세요.</p>}
 {job.state==='검토 대기'&&job.approved&&<button className="solid" disabled={busy} onClick={()=>change('apply')}><Check/>전체 승인 및 저장</button>}
 {job.state==='적용 완료'&&<button className="solid" disabled={busy} onClick={()=>change('undo')}><RotateCcw/>변경 되돌리기</button>}
 </div><button className="back" onClick={()=>{type(job.title);setMode(job.mode);newJob(job.project)}}>요청 편집 및 다시 시도<ChevronRight/></button>
 </>}
 </>}
 {page===3&&<><p>민규가 총괄합니다. 기본 설정에서 하루·소라·준·루미는 Qwen4 서버를 공유하고 테오는 DeepSeek로 검토합니다. 모델 변경은 이 브라우저의 다음 작업부터 반영됩니다.</p><div className="card">{studio.staff.map((s,i)=>staff(i))}</div></>}
 {page===4&&<div className="card"><h2>화면 테마</h2><div className="tabs themes">{[['system','시스템 설정'],['light','라이트'],['dark','다크']].map(([value,label])=><button key={value} aria-pressed={theme===value} className={theme===value?'on':''} onClick={()=>setTheme(value)}>{label}</button>)}</div>
 <hr/><h2>하이브리드 연결</h2><p>Codex · {online?'로그인됨':'터미널에서 codex login 필요'} · 업무 배정 및 최종 검토</p><p>Qwen4 35B-A3B · 127.0.0.1:11442 · {studio.qwenReady?'연결됨':'준비 중 또는 연결 끊김'}</p><p>Ollama · 127.0.0.1:11434</p>{studio.models.filter(m=>m!==studio.qwen4).map(m=><p key={m}>✓ {m}</p>)}<button className="solid" onClick={refresh}>연결 다시 확인</button><hr/><h2>저장 및 개인정보</h2><p>작업 기록과 백업은 이 PC의 mingyu-ai-studio/database에 보관됩니다. 요청, 코드 발췌와 직원 답변은 Codex로 전송됩니다. 모델 선택은 브라우저에 저장됩니다. 수정안은 기본적으로 승인 후 적용합니다.</p><button className="back" onClick={()=>{studio.staff.forEach((_,i)=>localStorage.removeItem('studio.q4.staff.'+i));setModels(studio.staff.map(s=>s[2]))}}>직원 모델 기본값 복원</button></div>}
 </article></main></>
}
createRoot(document.getElementById('root')).render(<App/>)
