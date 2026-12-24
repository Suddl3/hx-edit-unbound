'use strict';

// Only our fixed codes/structural metadata may reach a receipt. Never serialize
// a native exception message (it may include addresses, paths or user content).
class NativeExportDecodeError extends Error {
  constructor(code, actualTag) {
    super(code);this.code=code;this.steps=[];
    if(Number.isInteger(actualTag) && actualTag>=0 && actualTag<=0xffffffff)this.actualTag=actualTag;
  }
}
function nativeExportRead(step, fn) {
  try{return fn();}catch(error){
    const safe=error instanceof NativeExportDecodeError ? error : new NativeExportDecodeError('memory-read-failed');
    safe.steps.unshift(step);safe.steps=safe.steps.slice(0,8);throw safe;
  }
}

// Diagnostic observer only. Never calls an export/import, selects a row, changes
// a result, or schedules USB work. Install only in an explicitly opted-in launch.
function installNativeExportObserver(config, env) {
  const api = env || createNativeExportObserverApiWin();   // (macOS hands in its own: native_mac.js)
  config={...config};
  if (!config.request || (!config.repeat && (!Number.isInteger(config.slot) || config.slot < 1 || config.slot > 127 ||
      typeof config.path !== 'string' || !config.path))) throw Error('Invalid export observation');
  const sessionRequest=config.request;
  let active = null, revision = 0, stopped = false, sequence = 0, timer = null;
  let closed=false,proof=null,monitorFailed=false;
  let lastDevice=null, automaticDispatch=false, notificationReports=0;
  function invalidate(slots=null){
    revision++;proof=null;
    if(config.trackSlots)api.invalidate(true,slots);
  }
  const totalLimit=15000, unlockGrace=1500;
  const hooks = [];
  function clearTimer(){if(timer!==null){api.clearTimer(timer);timer=null;}}
  function evidence(){
    if(!active)return {};
    return {initialRevision:active.revision,currentRevision:revision,initialDevice:active.device,
      workerStarted:active.worker,workerReturned:active.returned,
      notifications:active.notifications,settings:active.settings,
      ...(active.returned ? {currentDevice:active.finishedDevice,nativeResult:active.result.result,
        nativeDetails:active.result.details,timing:timing()} : {})};
  }
  function timing(){return {workerMs:active.finishedAt-active.started,
    unlockAfterWorkerMs:active.unlockedAt===null?null:active.unlockedAt-active.finishedAt};}
  function emit(stage, fields) { api.emit({type:'irExportObservation', request:config.request, stage, ...fields}); }
  function stop(reason, fields = {}) {
    if (stopped) return;
    const diagnostic=evidence();clearTimer();stopped = true;active = null;
    emit('discarded', {reason,...diagnostic,...fields});
  }
  function armDeadline(){
    clearTimer();const observed=active.sequence;
    timer=api.setTimer(()=>{
      if(stopped || !active || active.sequence!==observed)return;
      timer=null;
      attempt('deadline',()=>{
        if(api.now()<active.deadline){armDeadline();return;}
        stop(active.returned?'export-ui-lock-timeout':'timeout');
      });
    },Math.max(1,active.deadline-api.now()));
  }
  function finishIfReady(){
    if(!active || !active.returned)return;
    if(api.now()>=active.deadline){stop('export-ui-lock-timeout');return;}
    if(revision!==active.revision){stop('inventory-or-device-changed');return;}
    if(active.lockPhase!==2)return;
    // Results and device identity were copied at worker return. Never retain or
    // dereference its result dictionary/manager pointer in a delayed callback.
    clearTimer();stopped=true;
    if(config.trackSlots)proof={request:config.request,sequence:active.sequence,
      slot:config.slot,device:active.device,revision,epoch:active.slotEpoch};
    emit('completed',{sequence:active.sequence,slot:config.slot,path:config.path,
      device:active.device,revision,result:active.result.result,details:active.result.details,
      notifications:active.notifications,settings:active.settings,timing:timing()});
    active=null;
  }
  function attempt(phase,fn) {
    try { fn(); } catch (error) {
      if(config.trackSlots){monitorFailed=true;invalidate();}
      const fault={phase,code:'unexpected-observer-error',steps:[]};
      if(error instanceof NativeExportDecodeError){
        fault.code=error.code;fault.steps=error.steps;
        if(error.actualTag!==undefined)fault.actualTag=error.actualTag;
      }
      stop('native-observation-fault', {fault,workerStarted:!!(active && active.worker),
        notifications:active?active.notifications:[],settings:active?active.settings:[]});
    }
  }
  function same(a,b) { return a === b; }
  function matches(batch) {
    return batch.indices.length === 1 && batch.paths.length === 1 &&
      batch.indices[0] === config.slot - 1 && batch.paths[0] === config.path;
  }
  function beginSubmission(batch,manager) {
        if(config.repeat){
          if(active){stop('overlapping-export');return;}
          if(batch.indices.length!==1 || batch.paths.length!==1 ||
              !Number.isInteger(batch.indices[0]) || batch.indices[0]<0 || batch.indices[0]>126 ||
              typeof batch.paths[0]!=='string' || !/\.wav$/i.test(batch.paths[0]))return;
          config.slot=batch.indices[0]+1;config.path=batch.paths[0];
          config.request=sessionRequest+':'+(sequence+1);
          stopped=false;proof=null;
        }
        if (!matches(batch)) { if (active) stop('overlapping-export'); return; }
        if (active) { stop('overlapping-export'); return; }
        if(config.trackSlots && api.forget)api.forget(config.slot);
        const device=api.device(manager);
        if(lastDevice!==null && lastDevice!==device)invalidate();
        lastDevice=device;
        active = {sequence:++sequence, manager:api.identity(manager),
          device, revision, started:api.now(), worker:false,
          notifications:[], settings:[], lockPhase:0, returned:false,unlockedAt:null};
        if(config.trackSlots)active.slotEpoch=api.slotEpoch();
        active.deadline=active.started+totalLimit;
        emit('submitted', {sequence:active.sequence, slot:config.slot, path:config.path,
          device:active.device, revision});
        armDeadline();
        return true;
  }
  hooks.push(api.attach('submit', {
    onEnter(args) {
      if (closed || monitorFailed || (stopped && !config.repeat)) return;
      attempt('submit',() => {
        const batch=api.submission(args);
        // If nested interception is delivered on a different Frida/platform
        // version, the explicitly armed call must not become a second export.
        if(automaticDispatch && active && !active.worker && matches(batch) &&
            active.manager===api.identity(this.self))return;
        beginSubmission(batch,this.self);
      });
    }
  }));
  hooks.push(api.attach('worker', {
    onEnter(args) {
      this.observedSequence = null;
      if (stopped || !active) return;
      attempt('worker-enter',() => {
        const batch = api.job(args[1]);
        if (!matches(batch) || !same(active.manager,api.identity(this.self))) {
          stop('worker-mismatch'); return;
        }
        if (active.worker) { stop('overlapping-worker'); return; }
        active.worker = true;
        this.observedSequence = active.sequence;
        this.observedManager = this.self;
        this.observedResult = args[2];
      });
    },
    onLeave() {
      if (stopped || !active || this.observedSequence !== active.sequence) return;
      attempt('worker-leave',() => {
        if (api.now()>=active.deadline) { stop('timeout'); return; }
        if(active.returned){stop('duplicate-worker-return');return;}
        const result = api.result(this.observedResult);
        const currentDevice=api.device(this.observedManager);
        active.result={result:result.result,details:result.details.slice()};
        active.finishedDevice=currentDevice;active.finishedAt=api.now();active.returned=true;
        if (revision !== active.revision || currentDevice !== active.device) {
          stop('inventory-or-device-changed', {initialRevision:active.revision,currentRevision:revision,
            initialDevice:active.device,currentDevice,nativeResult:result.result,
            nativeDetails:result.details,notifications:active.notifications,settings:active.settings}); return;
        }
        if (api.cancelled(this.observedManager) || result.result !== 0 ||
            result.details.length !== 1 || result.details[0] !== 0) {
          stop('native-export-failed'); return;
        }
        active.deadline=Math.min(active.deadline,active.finishedAt+unlockGrace);
        if(active.lockPhase!==2){
          emit('awaiting-unlock',{sequence:active.sequence,slot:config.slot,path:config.path,
            device:active.device,revision,result:result.result,details:active.result.details});
          armDeadline();
        }
        finishIfReady();
      });
    }
  }));
  // This entry dispatches IR changes AND task progress. The pinned handler's
  // EdLib_TaskProgress branch only updates its progress UI; do not mistake the
  // export's own progress for a slot mutation. The native export worker also
  // sets local UILockout true then false. UI delivery may follow worker return.
  // Require the pair within the bounded transaction, retaining mutation guards.
  hooks.push(api.attach('inventory', {onEnter(args) {
    if(closed || (stopped && !config.trackSlots) || monitorFailed)return;
    attempt('notification',() => {
      const name=api.notification(args);
      if(active && api.now()>=active.deadline){stop(active.returned?'export-ui-lock-timeout':'timeout');return;}
      // Retain the triggering name even when decoding its payload fails.
      if(active && active.notifications.length<16)active.notifications.push(
        typeof name==='string' && /^[A-Za-z0-9_.:-]{1,80}$/.test(name) ? name : '(unclassified)');
      // These exact edit-buffer events update the selected block/parameter,
      // not IR storage. The pinned 0x60c3f0 handler only dispatches IR Changed,
      // Deleted, Renamed and task-progress branches. Candidate57's five cursor
      // events otherwise discarded every verified slot during ordinary use.
      // Keep other EditBuffer events and arbitrary unknown messages guarded.
      let benign=name==='EdLib_TaskProgress' || name==='EditBuffer_ParamChanged' ||
          name==='EditBuffer_HelixCursorChange' ||
          // Adding or removing a block, or loading another preset, changes the preset in the
          // edit buffer. The User IR library is global to the device and reports its own
          // changes through the Librarian_HelixIR* events below. In the Candidate59 owner
          // session, adding one NAM block discarded all proof and re-read every slot before
          // the NAM tab could show slot numbers or offer Use on Floor. Exact names only.
          name==='EditBuffer_HelixBlockAdded' || name==='EditBuffer_HelixBlockRemoved' ||
          name==='EditBuffer_PresetContentsWillChange' || name==='EditBuffer_PresetContentsDidChange' ||
          // Same for recalling a snapshot or loading a preset on the device: parameter values and
          // blocks change, the IR library does not. On the Floor (November 13) one snapshot change
          // discarded all proof twice (Will/Did), and the NAM categories showed no captures.
          name==='EditBuffer_HelixSnapshotWillChange' || name==='EditBuffer_HelixSnapshotDidChange' ||
          name==='EditBuffer_DevicePresetChanged';
      if(name==='Device_SettingChanged' && (active || api.busy)) {
        const setting=api.setting(args);
        if(api.busy && setting.name==='UILockout')api.busy(setting.value);
        if(active && active.settings.length<16)active.settings.push(setting);
        // A strictly decoded local UI lock changes busy presentation, not the
        // content of permanent IR slots. Imports/previews emit this pair too.
        const localLock=setting.name==='UILockout' && setting.onDevice===false &&
            setting.isUndo===false && setting.resetAll===false;
        if(localLock && !active)benign=true;
        if(active && active.worker && localLock &&
            ((active.lockPhase===0 && setting.value===true) ||
             (active.lockPhase===1 && setting.value===false))) {
          active.lockPhase++;benign=true;
          if(active.lockPhase===2)active.unlockedAt=api.now();
        }
      }
      if(['Librarian_HelixIRChanged','Librarian_HelixIRDeleted','Librarian_HelixIRRenamed'].includes(name) && api.changedSlot){
        const slot=api.changedSlot(args);
        if(!Number.isInteger(slot)||slot<1||slot>128)throw new NativeExportDecodeError('invalid-notification-slot');
        // The pinned handler addresses exactly this zero-based native row.
        // Preview storage has no permanent-library identity to invalidate.
        if(slot<128){
          if(active)stop('inventory-or-device-changed');
          invalidate([slot]);
        }
        if(notificationReports++<32)emit('slot-changed',{reason:name,slot});
        benign=true;
      }
      if(!benign){
        if(notificationReports++<32)emit('invalidated',{reason:typeof name==='string' && /^[A-Za-z0-9_.:-]{1,80}$/.test(name)?name:'unclassified-notification'});
        invalidate();
      }
      finishIfReady();
    });
  }}));
  emit('ready', {slot:config.slot,path:config.path});
  return {
    revision:()=>revision,
    available:()=>!closed && !monitorFailed,
    slotsChanged(slots){
      if(closed || !Array.isArray(slots))return false;
      const changed=[...new Set(slots.filter(slot=>Number.isInteger(slot)&&slot>=1&&slot<128))];
      if(!changed.length)return false;
      if(active)stop('known-slot-change');
      invalidate(changed);return true;
    },
    inventoryChanged(){
      if(closed)return;
      if(active)stop('inventory-or-device-changed');
      invalidate();
    },
    automaticSubmit(request,manager,args,submit){
      if(!config.automatic || !config.repeat || closed || monitorFailed || active ||
          automaticDispatch || typeof submit!=='function')return false;
      let accepted=false;
      attempt('automatic-submit',()=>{
        const batch=api.submission(args);
        if(!request || request.revision!==revision || (request.device!==0x210001 && request.device!==0x210004) ||
            api.device(manager)!==request.device || batch.indices.length!==1 ||
            batch.paths.length!==1 || batch.indices[0]!==request.slot-1 ||
            batch.paths[0]!==request.path || !Number.isInteger(request.slot) ||
            request.slot<1 || request.slot>127)return;
        if(beginSubmission(batch,manager)!==true)return;
        if(!active || active.revision!==request.revision){stop('inventory-or-device-changed');return;}
        automaticDispatch=true;
        try{submit();accepted=!monitorFailed;}
        finally{automaticDispatch=false;}
      });
      return accepted;
    },
    connectionChanged(){
      if(closed)return;
      if(active)stop('connection-changed');
      proof=null;
      if(config.trackSlots)api.invalidate(false); // A disconnect must also discard presentation history.
    },
    publish(value){
      if(!config.trackSlots || closed || monitorFailed || !proof || !value ||
          revision!==proof.revision || api.slotEpoch()!==proof.epoch ||
          ['request','sequence','slot','device','revision'].some(key=>value[key]!==proof[key]) ||
          typeof value.contentId!=='string' || !/^[0-9a-f]{64}$/.test(value.contentId))return false;
      const accepted=api.publish({...proof,contentId:value.contentId})===true;
      proof=null; // Never accept a duplicate/stale receipt.
      return accepted;
    },
    close() { clearTimer();stopped=true;closed=true;active=null;invalidate();for(const hook of hooks)hook.detach(); }
  };
}
