// After a genuine loss the page points at likely people; only a click resumes.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {Flight,TargetSync,identityStatus,identityAdvice,onboardView,returnHints,trackMark}=require('./controller');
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
  assert.deepEqual(returnHints(snap(1,[person(9,{coasting:true})],block({state:'proposed',proposal:9})),f),{proposal:null,similar:[]});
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
