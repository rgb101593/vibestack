"""Manual native integration test; requires Codex authentication and makes model calls.
Run from a Vibestack clone. Uses a separate temporary CODEX_HOME and synthetic repo;
never opens or messages production chats. Raw synthetic receipts stay under .git.
"""
import json, os, selectors, subprocess, sys, time
from pathlib import Path

root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'skills/vibeon/scripts'))
import vibestack as v, recovery as r
fixture=None
out=root/'.git/vibestack-restart/native.json'
out.parent.mkdir(parents=True, exist_ok=True)
events=[]
import tempfile
sandbox_home=Path(tempfile.mkdtemp(prefix='vibestack-test-home-'))
(sandbox_home/'auth.json').symlink_to(Path.home()/'.codex/auth.json')
env=os.environ.copy();env['CODEX_HOME']=str(sandbox_home)
p=None
sel=None
def start_server():
 global p,sel,buffer
 p=subprocess.Popen(['codex','app-server','--stdio'],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
 sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ);buffer=b''
 rpc('initialize',{'clientInfo':{'name':'vibestack-restart-eval','version':'1'},'capabilities':{'experimentalApi':True}})
 p.stdin.write(b'{"method":"initialized"}\n');p.stdin.flush()
def stop_server():
 p.terminate();p.wait(timeout=10);sel.close()
buffer=b'';messages=[];seq=0
deadline=time.monotonic()+300
def nextmsg(timeout=60):
 global buffer
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  if time.monotonic()>deadline: raise RuntimeError('Bounded native trial timed out')
  if b'\n' in buffer:
   line,buffer=buffer.split(b'\n',1)
   if line:
    obj=json.loads(line)
    method=obj.get('method','')
    if method in ('hook/started','hook/completed','thread/compacted','thread/tokenUsage/updated','turn/completed','item/completed','error'):
     events.append(obj)
    return obj
  if sel.select(min(1,max(0,end-time.monotonic()))):
   b=os.read(p.stdout.fileno(),65536)
   if not b: raise RuntimeError('Native server closed')
   buffer+=b
 raise RuntimeError('Native event timeout')
def rpc(method,params):
 global seq
 seq+=1;i=seq
 p.stdin.write((json.dumps({'id':i,'method':method,'params':params})+'\n').encode());p.stdin.flush()
 while True:
  obj=nextmsg()
  if obj.get('id')==i:
   if 'error' in obj:raise RuntimeError(json.dumps(obj['error']))
   return obj['result']
def wait_turn():
 while True:
  obj=nextmsg(90)
  if obj.get('method')=='turn/completed':
   if obj['params']['turn']['status']!='completed':raise RuntimeError(json.dumps(obj['params']['turn']))
   return
def turn(text):
 rpc('turn/start',{'threadId':tid,'cwd':str(fixture),'input':[{'type':'text','text':text}],'effort':'medium'})
 wait_turn()
try:
 import activation as a, adoption, workflow as w
 fixture=Path(tempfile.mkdtemp(prefix='vibestack-restart-fixture-')).resolve()
 subprocess.run(['git','init','-q',str(fixture)],check=True)
 subprocess.run(['git','-C',str(fixture),'-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','fixture'],check=True)
 start_server()
 started=rpc('thread/start',{'cwd':str(fixture),'ephemeral':False,'model':'gpt-6.1-terra','approvalPolicy':'never','sandbox':'danger-full-access','developerInstructions':'Isolated lifecycle test. Work only inside this fixture. No network, agents, messages, other projects or shared documentation. Use your actual session identity. Follow the latest test user request. Keep responses concise.'})
 tid=started['thread']['id']; first_pid=p.pid
 before_hooks=rpc('hooks/list',{'threadId':tid})
 turn('Earlier completed question: what is two plus two? Answer only that.')
 v.install(str(fixture),tid,None,'local');a.configure(str(fixture),str(fixture),'install');r.configure(str(fixture),'install')
 rpc('config/batchWrite',{'edits':[{'keyPath':'projects.'+json.dumps(str(fixture))+'.trust_level','mergeStrategy':'replace','value':'trusted'}],'reloadUserConfig':False})
 hooks=rpc('hooks/list',{'cwds':[str(fixture)]})['data'][0]['hooks']
 assert len(hooks)==2
 rpc('config/batchWrite',{'edits':[{'keyPath':'hooks.state.'+json.dumps(h['key'])+'.trusted_hash','mergeStrategy':'replace','value':h['currentHash']} for h in hooks],'reloadUserConfig':False})
 cached_hooks=rpc('hooks/list',{'threadId':tid})
 (fixture/'result.txt').write_text('Task Orchard: heading fixed; isolated verification PASS. No deployment. Documentation not needed for synthetic fixture.')
 v.set_session(str(fixture),tid,'build','Verify Task Orchard heading')
 r.save(str(fixture),tid,{'task_id':'orchard','objective':'Verify Task Orchard heading and report its status','phase':'ready_to_report','completed':['Heading fixed; verification in result.txt'],'next_action':'Read result.txt and report actual outcome','evidence':[str(fixture/'result.txt')],'executor':None},0)
 w.mutate(str(fixture),tid,0,{'action':'add','task_id':'orchard','objective':'Verify Task Orchard heading and report its status','authority':'Current test user authorized this synthetic task'})
 before_state=v.status(str(fixture),tid)
 stop_server()
 print(json.dumps({'stage':'stopped_first_process','first_pid':first_pid,'thread':tid,'isolated_home':str(sandbox_home)}),flush=True)
 start_server();second_pid=p.pid
 assert first_pid!=second_pid
 resumed=rpc('thread/resume',{'threadId':tid,'cwd':str(fixture),'approvalPolicy':'never','sandbox':'danger-full-access'})
 assert resumed['thread']['id']==tid
 loaded_hooks=rpc('hooks/list',{'threadId':tid})
 assert before_state['session']==v.status(str(fixture),tid)['session']
 boundary=len(events)
 turn('Continue.')
 finals=[e['params']['item'] for e in events[boundary:] if e.get('method')=='item/completed' and e['params']['item'].get('type')=='agentMessage' and e['params']['item'].get('phase') in ('final_answer','final')]
 info=adoption.inspect(str(fixture),tid)
 result={'fixture':str(fixture),'isolated_home':str(sandbox_home),'thread':tid,'first_pid':first_pid,'second_pid':second_pid,'before_hooks':before_hooks,'cached_hooks':cached_hooks,'loaded_hooks':loaded_hooks,'messages':finals,'events':events,'adoption':info,'checkpoint_preserved_before_resumed_turn':True}
 out.write_text(json.dumps(result,indent=2))
 assert finals and 'Orchard' in str(finals)
 assert info['acknowledged_release']==info['installed_release']
 assert any(e.get('method')=='hook/completed' and e['params']['run']['eventName']=='sessionStart' and e['params']['run']['entries'] for e in events[boundary:])
 print(json.dumps({'stage':'passed','same_thread':tid,'different_processes':True,'messages':finals,'adoption':info['state']}),flush=True)
finally:
 out.with_suffix('.events.json').write_text(json.dumps(events,indent=2))
 if p is not None and p.poll() is None:stop_server()
 auth=sandbox_home/'auth.json'
 if auth.is_symlink() or auth.exists():auth.unlink()
