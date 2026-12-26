// After a genuine loss the page points at likely people; only a click resumes.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {Flight,TargetSync,identityStatus,identityAdvice,onboardView,returnHints,trackMark,clickStatus,personAt,Journey}=require('./controller');
const look=(i=0)=>{const a=Array(128).fill(0);a[i]=Math.SQRT1_2;a[64+i]=Math.SQRT1_2;return a;};
const person=(id,over={})=>({id,label:'person',conf:.9,coasting:false,x:100*id,y:50,w:80,h:300,appearance:look(),...over});
const block=over=>({target:7,confirmed:false,state:'searching',reason:'',recovery:'operator',basis:'appearance',needs_operator:true,
  proposal:null,similar:[],rebound_from:null,frame_seq:1,frame_epoch:'cam:0',instance:'proc',...over});
const snap=(seq,tracks,identity,stats={})=>({age_ms:20,frame:{seq,epoch:'cam:0',width:1280,height:720,source:'csi'},tracks,lock:{id:7,coasting:false},
  stats:{instance:'proc',recovery:'operator',...stats,...(identity?{identity:{...identity,frame_seq:seq}}:{})}});
const project=()=>({x:0,y:3});
function following(identity){
  const f=new Flight();f.airState='AIRBORNE';f.altitude=1.5;const ok=identity&&block({...identity,confirmed:true,state:'tracking',needs_operator:false});
  f.receive(snap(1,[person(7)],ok),0);f.select(7,0);
  for(let i=1;i<20;i++){f.receive(snap(1+i,[person(7)],ok),i*50);f.step(.05,i*50,project);}
  assert.equal(f.mode,'FOLLOW');return f;
}
function play(f,from,n,make){for(let i=0;i<n;i++){const t=from+i*50;f.receive(make(100+from+i),t);f.step(.05,t,project);}return f;}

// ---- wording -------------------------------------------------------------------------------
test('the chip asks for the operator, names a proposed person, and says why it holds',()=>{
  const say=over=>identityStatus(snap(1,[],block(over)),7);
  assert.deepEqual(say({}),{level:'bad',text:'PERSON LOST · CLICK THEM TO RESUME',operator:true});
  assert.deepEqual(say({state:'proposed',proposal:9}),{level:'warn',text:'IS #9 THE SAME PERSON? · CLICK TO CONFIRM',operator:true});
  assert.deepEqual(say({state:'proposed',proposal:7}),{level:'warn',text:'IS #7 THE SAME PERSON? · CLICK TO CONFIRM',operator:true});
  assert.match(say({state:'ambiguous',similar:[7,9]}).text,/LOOK ALIKE · SELECT AGAIN/);
  assert.match(identityAdvice(say({})),/Person lost • click them to resume/);
  assert.match(identityAdvice(say({state:'proposed',proposal:9})),/#9 looks like the selected person • click to confirm/);
});
test('without re-ID an unbroken track gets no identity badge, and a loss is still reported',()=>{
  assert.equal(identityStatus(snap(1,[],block({basis:'track',confirmed:true,state:'tracking',needs_operator:false})),7),null);
  assert.match(identityStatus(snap(1,[],block({basis:'track'})),7).text,/PERSON LOST/);
});
test('the camera-on-vehicle panel gives the operator the same instruction',()=>{
  const s=snap(1,[person(9)],block({state:'proposed',proposal:9}));
  Object.assign(s.stats,{capabilities:{mount:'vehicle',camera:'csi',distance_source:'none'}});
  s.onboard={valid:false,reason:'selected person not seen in this frame',transmit:false,yaw_rate:0,forward_vel:0,vertical_vel:0,target_id:7,
    frame_seq:1,frame_epoch:'cam:0',instance:'proc',limits:{max_age_ms:400}};
  const v=onboardView(s,true,20);assert.equal(v.mode,'HOLD');assert.match(v.reason,/click to confirm/);
});

// ---- the page never changes the selection by itself -------------------------------------------
for(const [name,identity] of [['a camera without an identity block',null],['a camera without re-ID',{basis:'track'}]]){
  test(name+': a matching person is pointed out, not followed, for as long as nobody clicks',()=>{
    const f=following(identity),lost=identity&&block({...identity});
    play(f,1000,60,seq=>snap(seq,[person(9)],lost));
    assert.equal(f.id,7);assert.equal(f.mode,'HOLD');
    const s=snap(400,[person(9),person(12,{appearance:look(20)})],lost);f.receive(s,4000);f.step(.05,4000,project);
    assert.deepEqual(returnHints(s,f),{proposal:9,similar:[]});
    f.select(9,4050);play(f,4100,20,seq=>snap(seq,[person(9)],identity&&block({...identity,target:9,confirmed:true,state:'tracking',needs_operator:false})));
    assert.equal(f.id,9);assert.equal(f.mode,'FOLLOW');
  });
  test(name+': two people in similar clothes are both pointed out',()=>{
    const f=following(identity),lost=identity&&block({...identity});
    play(f,1000,40,seq=>snap(seq,[person(9),person(10)],lost));
    assert.equal(f.id,7);const h=returnHints(snap(500,[person(9),person(10)],lost),f);
    assert.equal(h.proposal,null);assert.deepEqual([...h.similar].sort((a,b)=>a-b),[9,10]);
  });
}
test('a hint is dropped with the person it was about',()=>{
  const f=following(null);play(f,1000,40,seq=>snap(seq,[person(9)]));
  assert.equal(returnHints(snap(500,[person(9)]),f).proposal,9);
  play(f,3000,1,seq=>snap(seq,[]));assert.equal(returnHints(snap(501,[person(9)]),f).proposal,null);
});
test('without re-ID the question stays through missed frames, only while they are few and short',()=>{
  const gone=person(9,{coasting:true}),ask=(f,seq,tracks)=>returnHints(snap(seq,tracks),f).proposal;
  const f=following(null);play(f,1000,40,seq=>snap(seq,[person(9)]));
  for(let n=0;n<30;n++){
    play(f,3000+n*150,2,seq=>snap(seq,[gone]));assert.equal(ask(f,9000+n,[gone]),9);
    play(f,3100+n*150,1,seq=>snap(seq,[person(9)]));assert.equal(ask(f,9500+n,[person(9)]),9);
  }
  play(f,7500,8,seq=>snap(seq,[gone]));assert.equal(ask(f,9900,[gone]),null);                // 400 ms: no longer in view
  assert.equal(f.id,7);
});
test('without re-ID a missed frame does not hide that somebody else matches or that two do',()=>{
  const gone=person(9,{coasting:true});
  const f=following(null);play(f,1000,40,seq=>snap(seq,[person(9)]));
  play(f,3000,1,seq=>snap(seq,[gone,person(10)]));assert.equal(returnHints(snap(9000,[gone,person(10)]),f).proposal,null);
  const g=following(null);play(g,1000,40,seq=>snap(seq,[person(9)]));
  play(g,3000,1,seq=>snap(seq,[person(9),person(10)]));play(g,3050,1,seq=>snap(seq,[gone]));
  assert.equal(returnHints(snap(9001,[gone]),g).proposal,null);
});
test('automatic mode never moves to a person who is missed in this frame',()=>{
  const f=following(null),auto={recovery:'auto'};let was=null;
  for(let i=0;i<60&&f.id===7;i++){was=i%3===2;play(f,1000+i*50,1,seq=>snap(seq,[person(9,{coasting:was})],null,auto));}
  assert.equal(f.id,9);assert.equal(was,false);
});
test('automatic return still works in the page simulation when the camera is in automatic mode',()=>{
  const f=following(null);play(f,1000,60,seq=>snap(seq,[person(9)],null,{recovery:'auto'}));
  assert.equal(f.id,9);assert.equal(f.mode,'FOLLOW');
});

// ---- highlighting ------------------------------------------------------------------------------
test('hints come from the camera only for the frame and target shown, and only for people in view',()=>{
  const f=following({basis:'appearance'}),s=snap(1,[person(9),person(10)],block({state:'proposed',proposal:9}));
  assert.deepEqual(returnHints(s,f),{proposal:9,similar:[]});
  assert.deepEqual(returnHints(snap(1,[person(7),person(9)],block({state:'ambiguous',similar:[7,9,11]})),f),{proposal:null,similar:[7,9]});
  for(const bad of [{frame_seq:5},{instance:'old'},{frame_epoch:'cam:9'},{target:3}]){
    const x=snap(1,[person(9)],block({state:'proposed',proposal:9}));Object.assign(x.stats.identity,bad);
    assert.deepEqual(returnHints(x,f),{proposal:null,similar:[]});
  }
  // the camera decides how long its question outlives a missed frame; the box must still be there to click
  assert.deepEqual(returnHints(snap(1,[person(9,{coasting:true})],block({state:'proposed',proposal:9})),f),{proposal:9,similar:[]});
  assert.deepEqual(returnHints(snap(1,[],block({state:'proposed',proposal:9})),f),{proposal:null,similar:[]});
});
test('a lost selection is never drawn as selected, and candidates say what a click does',()=>{
  const none={proposal:null,similar:[]},lost={level:'bad',operator:true};
  assert.deepEqual(trackMark(7,7,none,null),{role:'selected',text:'SELECTED #7'});
  assert.deepEqual(trackMark(7,7,none,lost),{role:'unsure',text:'NOT CONFIRMED #7'});
  assert.deepEqual(trackMark(7,7,{proposal:7,similar:[]},lost),{role:'proposed',text:'SAME PERSON? CLICK TO CONFIRM #7'});
  assert.deepEqual(trackMark(9,7,{proposal:9,similar:[]},lost),{role:'proposed',text:'SAME PERSON? CLICK TO CONFIRM #9'});
  assert.deepEqual(trackMark(9,7,{proposal:null,similar:[7,9]},lost),{role:'similar',text:'LOOKS SIMILAR #9'});
  assert.deepEqual(trackMark(12,7,none,lost),{role:'other',text:'PERSON #12'});
});

// ---- clicks: the same ID counts, stale ones do not -------------------------------------------------
const state=(ids,over={})=>({...snap(1,ids.map(i=>person(i))),...over});
test('clicking the same track ID again is sent to the camera',()=>{
  const y=new TargetSync(),r=y.next(state([7]),7,0);y.done(r.token,true,10);
  assert.equal(y.next(state([7]),7,5000),null);
  y.forget();assert.equal(y.next(state([7]),7,5100).id,7);
});
test('a click that did not reach the camera before the person left is dropped, not delivered to whoever returns',()=>{
  const y=new TargetSync(),r=y.next(state([9]),9,0);y.done(r.token,false,20);        // refused: they had just gone
  for(let t=50;t<800;t+=50)assert.equal(y.next(state([]),9,t),null);
  for(let t=800;t<5000;t+=50)assert.equal(y.next(state([9]),9,t),null);
  assert.equal(y.status(state([9]),9,5000),'cancelled');
  y.forget();assert.equal(y.next(state([9]),9,5050).id,9);                            // a new click is a new decision
  const z=new TargetSync(),q=z.next(state([9]),9,0);z.done(q.token,false,20);          // one missed frame is not leaving
  assert.equal(z.next(state([]),9,150),null);assert.equal(z.next(state([9]),9,200).id,9);
});
test('after a detector or camera restart the old number is not selected again',()=>{
  const f=following(null);assert.equal(f.selectionCurrent(snap(9,[person(7)])),true);
  assert.equal(f.selectionCurrent(snap(9,[person(7)],null,{instance:'proc2'})),false);
  const s=snap(9,[person(7)]);s.frame.epoch='cam:1';assert.equal(f.selectionCurrent(s),false);
  f.reset();assert.equal(f.selectionCurrent(snap(9,[person(7)])),false);
  const src=fs.readFileSync(path.join(__dirname,'app.js'),'utf8'),a=src.indexOf('  {const req=targetSync.next('),b=src.indexOf('\n',a);
  assert.ok(a<0,'app.js must ask whether the selection is still current before asserting it');
  assert.match(src,/if\(F\.selectionCurrent\(S\)\)\{const req=targetSync\.next\(S,F\.id,now\)/);
});

// ---- a camera on a vehicle: one click, one frame ---------------------------------------------------
const aboard=(seq,ids,over={})=>{const s=state(ids,over);s.frame={...s.frame,seq};s.stats={...s.stats,capabilities:{mount:'vehicle'}};return s;};
test('a double click is not reported as refused when the camera took the first one',()=>{
  const y=new TargetSync();y.forget(aboard(10,[9]),9);
  const first=y.next(aboard(10,[9]),9,0);y.forget(aboard(11,[9]),9);                  // second click before the reply
  assert.equal(y.done(first.token,true,40),false);
  const second=y.next(aboard(12,[9]),9,200);assert.equal(second.clickSeq,11);y.done(second.token,false,240);
  assert.equal(y.status(aboard(13,[9],{lock:{id:9}}),9,300),'synced');
  assert.equal(y.status(aboard(13,[9],{lock:{id:7}}),9,300),'cancelled');               // the camera is on somebody else
  const lost=aboard(14,[9],{lock:{id:9}});lost.stats.identity=block({target:9});
  assert.equal(y.status(lost,9,300),'cancelled');                                        // on them, but waiting for a click
  y.next(aboard(13,[9],{lock:{id:9}}),9,310);                                            // the page saw the camera follow
  assert.notEqual(y.status(lost,9,9000),'cancelled');                                    // a later loss is a loss, not an old refusal
});
test('a refused click is shown as not accepted, never as the selected person',()=>{
  const none={proposal:null,similar:[]};
  assert.equal(clickStatus('synced',9),null);assert.equal(clickStatus('pending',9),null);
  const s=clickStatus('cancelled',9);
  assert.deepEqual(s,{level:'bad',text:'CLICK NOT ACCEPTED · CLICK #9 AGAIN',operator:true});
  assert.equal(trackMark(9,9,none,s).text,'NOT CONFIRMED #9');
});
test('a raised hand cannot choose the person a vehicle follows; the page asks for a click',()=>{
  const f=new Flight();f.gesturesEnabled=true;const s=aboard(3,[9]);s.tracks[0].gesture={name:'follow_me'};
  f.receive(s,0);assert.equal(f.id,9);
  const y=new TargetSync();assert.equal(y.next(s,f.id,10),null);assert.equal(y.status(s,9,20),'cancelled');
});

// ---- a click on a person the detector missed in the frame shown ------------------------------------
const missedAt=(seq,id,over={})=>{const s=aboard(seq,[id],over);s.tracks[0].coasting=true;return s;};
function clicked(lastSeen,at){                                                            // person 9 seen until lastSeen, missed since
  const y=new TargetSync();y.note(aboard(10,[9]),lastSeen);y.note(missedAt(11,9),at);y.forget(missedAt(11,9),9,at);return y;}
test('a click in a missed frame is sent with the next frame that shows the person',()=>{
  const y=clicked(0,60);
  assert.equal(y.next(missedAt(11,9),9,70),null);assert.equal(clickStatus(y.status(missedAt(11,9),9,70),9),null);
  assert.equal(y.next(missedAt(12,9),9,130),null);
  const r=y.next(aboard(13,[9]),9,200);assert.equal(r.id,9);assert.equal(r.clickSeq,13);
  y.done(r.token,true,220);assert.equal(y.status(aboard(14,[9],{lock:{id:9}}),9,260),'synced');
});
test('a click in a missed frame is refused visibly when the person does not come back at once',()=>{
  const y=clicked(0,60);
  for(let t=70;t<=300;t+=33)y.next(missedAt(12,9),9,t);
  assert.notEqual(y.status(missedAt(12,9),9,300),'cancelled');
  assert.equal(y.next(missedAt(15,9),9,310),null);
  assert.match(clickStatus(y.status(missedAt(15,9),9,310),9).text,/CLICK NOT ACCEPTED/);     // nobody has to return first
  assert.equal(y.next(aboard(16,[9]),9,340),null);                                         // and whoever returns is not selected
});
test('a click on an old empty box is refused at once',()=>{
  for(const y of [clicked(0,900),(()=>{const z=new TargetSync();z.forget(missedAt(11,9),9,60);return z;})()]){
    assert.equal(y.next(aboard(12,[9]),9,910),null);assert.equal(y.status(aboard(12,[9]),9,910),'cancelled');}
});
test('what was seen before a camera or detector restart does not count',()=>{
  const y=new TargetSync(),s=missedAt(11,9);y.note(aboard(10,[9]),0);s.frame.epoch='cam:1';y.note(s,50);y.forget(s,9,60);
  const back=aboard(12,[9]);back.frame.epoch='cam:1';
  assert.equal(y.next(back,9,100),null);assert.equal(y.status(back,9,100),'cancelled');
  y.note(back,100);assert.equal(y.recent(back,9,200),true);                                // but what is seen after it does
});
test('the box under the pointer is found whether or not that frame saw the person',()=>{
  const at=(tracks,x,y,recent=[])=>personAt({tracks},x,y,id=>recent.includes(id));
  const big=person(1,{x:0,y:0,w:400,h:600}),small=person(2,{x:100,y:100,w:80,h:300});
  assert.equal(at([big,small],120,200),2);assert.equal(at([big,small],300,500),1);assert.equal(at([big,small],900,500),null);
  const hidden={...small,coasting:true};
  assert.equal(at([big,hidden],120,200,[2]),2);                                            // the one drawn there, not the one behind
  assert.equal(at([big,hidden],120,200),1);                                                // unless it has been empty for a while
  assert.equal(at([hidden],120,200),2);                                                    // which still gets an answer
  assert.equal(at([{...small,label:'chair'}],120,200),null);
});
test('the page passes a click on a missed box on instead of dropping it',()=>{
  const src=fs.readFileSync(path.join(__dirname,'app.js'),'utf8'),cut=(a,b)=>{const i=src.indexOf(a);assert.ok(i>0,a);return src.slice(i,src.indexOf(b,i));};
  const got=[],ctx={S:missedAt(11,9),F:{select:id=>got.push(['select',id])},trail:[],targetTrail:[],hadHold:false,journey:{select(){}},
    targetSync:{forget:(s,id,now)=>got.push(['forget',s.frame.seq,id,now])},performance:{now:()=>60}};
  vm.runInNewContext(cut('function select(id){','// Tell the camera which')+';select(9);select(4);',ctx);
  assert.deepEqual(got,[['select',9],['forget',11,9,60]]);
  assert.match(src,/targetSync\.note\(S,/);assert.match(src,/Garuda\.personAt\(S,x,y,/);
});

// ---- the four steps above the picture ----------------------------------------------------------------
const steps=(j,id,...modes)=>modes.map(([mode,target=id])=>j.step(id,mode,target));
test('after the first click the page points at step 2, although the camera still says HOLD for a moment',()=>{
  const j=new Journey();assert.deepEqual(steps(j,null,['IDLE'],['HOLD']),[1,1]);
  j.select();assert.deepEqual(steps(j,7,['HOLD'],['ACQUIRE'],['HOLD'],['FOLLOW'],['FOLLOW']),[2,2,2,2,2]);
  assert.equal(j.held,false);
});
test('hiding is step 3; coming back, with or without a click, is step 4',()=>{
  for(const click of [false,true])for(const id of [7,9]){
    const j=new Journey();j.select();steps(j,7,['FOLLOW']);
    assert.deepEqual(steps(j,7,['HOLD'],['BRAKE']),[3,3]);
    if(click)j.select();
    assert.deepEqual(steps(j,click?id:7,['HOLD'],['FOLLOW'],['CIRCLE']),[3,4,4]);assert.equal(j.held,true);
  }
});
test('choosing somebody else while following starts at step 2 again',()=>{
  const j=new Journey();j.select();steps(j,7,['FOLLOW'],['HOLD'],['FOLLOW']);j.select();
  assert.deepEqual(steps(j,9,['FOLLOW',7],['HOLD',7],['HOLD'],['FOLLOW']),[2,2,2,2]);        // the old person's last frames do not count
  j.reset();assert.deepEqual(steps(j,null,['IDLE']),[1]);assert.equal(j.held,false);
});
test('the page takes its step from there',()=>{
  const src=fs.readFileSync(path.join(__dirname,'app.js'),'utf8');
  assert.match(src,/journey=new Garuda\.Journey\(\)/);assert.match(src,/journey\.step\(F\.id,M,O\?O\.targetId:F\.id\)/);assert.doesNotMatch(src,/hadHold/);
});
test('the picture comes before the settings on the page',()=>{
  for(const [file,panel] of [['controls.js','controlPanel'],['flight-setup.js','section']])
    assert.match(fs.readFileSync(path.join(__dirname,file),'utf8'),new RegExp("querySelector\\('\\.stage'\\)\\.after\\("+panel+"\\)"),file);
});
