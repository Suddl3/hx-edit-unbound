// The memory of the program over many preset loads, without Playwright (which records every download and so grows by itself): only
// Runtime.evaluate over its own debugging port. Loads the presets 0 to 3 of the first setlist; edits nothing.
//     node live/memory1.js APP OUT HOSTJSON LOADS        (working set/private MB of each process, every 80 loads)
const path=require('path'),fs=require('fs'),{spawn,execFileSync}=require('child_process');
const [APP,OUT,HOST,LOADS]=process.argv.slice(2);const command=JSON.parse(HOST);command.push('--data',path.join(OUT,'data'));fs.mkdirSync(OUT,{recursive:true});
const env={...process.env,HXU_OFFSCREEN:'1',HXU_HOST:JSON.stringify(command)};delete env.ELECTRON_RUN_AS_NODE;
const exe=path.join(APP,'node_modules/electron/dist/electron.exe');
const child=spawn(exe,[APP,'--user-data-dir='+path.join(OUT,'profile'),'--remote-debugging-port=9377'],{cwd:APP,env,stdio:'ignore'});
const nap=ms=>new Promise(d=>setTimeout(d,ms));
(async()=>{let t;for(let i=0;i<60&&!t;i++){await nap(300);try{t=(await(await fetch('http://127.0.0.1:9377/json')).json()).find(x=>x.url.endsWith('/workbench.html'));}catch(_){}}
if(!t)throw Error('no page');const ws=new WebSocket(t.webSocketDebuggerUrl);await new Promise(d=>ws.onopen=d);let n=0;const wait=new Map();
ws.onmessage=e=>{const m=JSON.parse(e.data);if(wait.has(m.id)){wait.get(m.id)(m.result);wait.delete(m.id);}};
const ev=x=>new Promise(d=>{wait.set(++n,d);ws.send(JSON.stringify({id:n,method:'Runtime.evaluate',params:{expression:x,returnByValue:true}}));});
const mem=()=>execFileSync('powershell',['-NoProfile','-Command',`$n=@(${child.pid});$p=Get-CimInstance Win32_Process|?{$_.Name -eq 'electron.exe' -and ($_.ProcessId -eq ${child.pid} -or $_.ParentProcessId -eq ${child.pid})};($p|sort ProcessId|%{"$([int]($_.WorkingSetSize/1MB))/$([int]($_.PrivatePageCount/1MB))"}) -join ' '`]).toString().trim();
for(let i=0;i<40;i++){const r=await ev('!!(state&&state.preset&&state.blocks.length)');if(r.result.value)break;await nap(250);}
console.log('start',mem());
for(let k=1;k<=+LOADS;k++){await ev(`ask('preset',{setlist:0,number:${k%4}})`);await nap(200);if(k%80===0)console.log(k,'loads',mem(),(await ev('state.preset.number')).result.value);}
child.kill();process.exit(0);})().catch(e=>{console.log('FAIL',e.message);child.kill();process.exit(1);});
