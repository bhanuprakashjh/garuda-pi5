"""Render a self-contained visual replay of the virtual tests. No camera or network."""

import json
import sys
from pathlib import Path

from search_trial import trial

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Indoor follow • Simulation lab</title>
<style>
*{box-sizing:border-box}body{background:#09131f;color:#e4eef9;font:16px system-ui;margin:3% auto;padding:0 20px;max-width:1080px}
header,.row{display:flex;align-items:center;gap:15px;flex-wrap:wrap}h1{font-size:clamp(24px,4vw,42px);letter-spacing:-1.4px;margin:10px 0}
small,b{color:#5ae6c8}small{font:600 12px monospace;letter-spacing:2px}p{color:#b9c8d9;line-height:1.55}
article{border:1px solid #273c54;background:#101e2e;border-radius:14px;padding:18px;flex:1;min-width:min(350px,100%)}
canvas{width:100%;display:block;margin:12px 0;border-radius:8px;background:#091724}
button,select{background:#1b3147;color:#e4eef9;border:1px solid #405870;padding:9px 14px;border-radius:8px;font:inherit;cursor:pointer}
button{background:#5ae6c8;color:#0d2130;font-weight:700}input{flex:1;accent-color:#5ae6c8;min-width:100px}
#status{font:bold 14px monospace;color:#ffc575}#stamp{font:14px monospace}
.grid{display:flex;gap:16px;flex-wrap:wrap;margin:16px 0}strong{color:#ffc575}footer{margin:20px 0;color:#a9bacb;font-size:14px}</style>
<small>GARUDA &nbsp; / &nbsp; SIMULATION ONLY</small><h1>Finding the walker after a fast exit</h1>
<p>Top view · <strong>Walker</strong> · <b>Camera and field of view</b> · 1 m grid. The operator confirmation in this replay is scripted.</p>
<div class="row"><select id="scene" aria-label="Test scene"><option value="outward">Exit and walk away</option><option value="walk">Exit, stop and restart</option><option value="escape">Keep circling</option><option value="decline">No operator confirmation</option><option value="crowd">Two similar candidates</option></select><span id="status"></span></div>
<div class="grid"><article>Hold heading<canvas width="850" height="600" id="base"></canvas><span id="baseInfo"></span></article>
<article>Search toward the exit<canvas width="850" height="600" id="active"></canvas><span id="activeInfo"></span></article></div>
<div class="row"><button id="toggle">Play</button><input type="range" id="slider" min="0" value="0" aria-label="Simulation time"><span id="stamp"></span></div>
<p id="events"></p>
<h2>Search results</h2><p id="summary"></p>
<h2>Indoor route from simulated stereo and IMU</h2><article><canvas width="984" height="600" id="map"></canvas>
<p>Green path from S to G · Orange surfaces · Blue observed space · Dark cells unknown. Each cell spans 25 cm.</p><span id="mission"></span></article>
<footer>Offline simulation. The route uses a point vehicle and a single height slice. Both Basalt runs use synthetic sensors. These results do not validate flight.</footer>
<script>
const data=DATA, el=id=>document.getElementById(id), slider=el('slider'), button=el('toggle');
let pair,playing=false,previous=0;
function paint(id,points,i,person){
 const originY=el('scene').value==='escape'?290:80;
 const g=el(id).getContext('2d'), n=Math.min(i,points.length-1), p=points[n], x=500+p[1]*70,y=originY-p[2]*70;
 g.clearRect(0,0,850,600);g.strokeStyle='#203448';g.lineWidth=1;
 for(let a=10;a<900;a+=70){g.beginPath();g.moveTo(a,0);g.lineTo(a,600);g.moveTo(0,a);g.lineTo(850,a);g.stroke()}
 g.beginPath();g.moveTo(x,y);g.arc(x,y,570,p[3]-Math.atan(.8),p[3]+Math.atan(.8));g.closePath();g.fillStyle='#5ae6c821';g.fill();g.strokeStyle='#5ae6c885';g.stroke();
 function path(rows,j,k,color){
   g.beginPath();for(let a=0;a<=j;a++)g.lineTo(500+rows[a][k]*70,originY-rows[a][k+1]*70);
   g.lineWidth=4;g.strokeStyle=color;g.stroke();g.fillStyle=color;g.beginPath();g.arc(500+rows[j][k]*70,originY-rows[j][k+1]*70,11,0,Math.PI*2);g.fill()
 }
 path(pair[1],i,4,'#ffc575');path(points,n,1,'#5ae6c8');
 g.lineWidth=6;g.beginPath();g.moveTo(x,y);g.lineTo(x+30*Math.cos(p[3]),y+30*Math.sin(p[3]));g.stroke();
 el(id+'Info').textContent=p[6].toUpperCase()+'   ·   '+Math.hypot(person[4]-p[1],person[5]-p[2]).toFixed(2)+' m gap';
}
function draw(){
 const i=+slider.value,p=pair[1][i];paint('base',pair[0],i,p);paint('active',pair[1],i,p);
 el('stamp').textContent=p[0].toFixed(2)+' s';el('status').textContent=p[6].toUpperCase();
}
function load(){playing=false;button.textContent='Play';pair=data.traces[el('scene').value];slider.max=pair[1].length-1;slider.value=0;draw();
 el('events').textContent=(el('scene').value==='crowd'?'Only the selected walker is drawn. A second similar detection triggers a hold. ':'')+Object.entries(pair[2]).map(([k,v])=>typeof v==='number'?k+' '+v+' s':v).join('   ·   ')}
function tick(t){if(playing&&t-previous>=50){previous=t;slider.value=+slider.value+1;draw();if(+slider.value>=+slider.max){playing=false;button.textContent='Replay'}}requestAnimationFrame(tick)}
button.onclick=()=>{if(+slider.value===+slider.max)slider.value=0;playing=!playing;button.textContent=playing?'Pause':'Play'};
slider.oninput=draw;el('scene').onchange=load;load();slider.value=95;draw();requestAnimationFrame(tick);
const s=data.stats;el('summary').textContent='Resumed in '+s.passive.resumed+' / 90 passive trials, '+s.sweep_65.resumed+' / 90 with the 65° sweep and '+s.sweep_90.resumed+' / 90 with the 90° sweep. In the varied set, search resumed in '+s.varied_search.resumed+' / '+s.varied_search.losses+' exits. In '+s.negative_cases.trials+' challenge trials, there were '+s.negative_cases.incorrect_suggestions+' wrong suggestions and '+s.negative_cases.resumed+' resumptions. Operator approval is required after loss.';
const g=el('map').getContext('2d');
data.map.forEach((row,j)=>[...row].forEach((c,i)=>{g.fillStyle=({'?':'#091724','.':'#243d56','#':'#ffc575'})[c]||'#5ae6c8';g.fillRect(i*24,j*24,23,23);
if('SG'.includes(c)){g.fillStyle='#091724';g.font='bold 20px monospace';g.fillText(c,i*24+5,j*24+19)}}))
const run=data.route.route_replay;
el('mission').textContent=data.route.route.state+' · '+data.route.route.distance_m+' m route'+(run?' · '+run.poses+' estimated poses · '+(1000*run.rmse_m).toFixed(1)+' mm RMS position error on the synthetic route replay.':'');
</script></html>"""


def build(root, results):
    traces = {}
    for scene in ("outward", "walk", "escape", "decline", "crowd"):
        passive, active = [], []
        trial(scene, enabled=False, trace=passive)
        summary = trial(scene, trace=active)
        traces[scene] = [passive, active, summary["events"]]
    data = {
        "traces": traces,
        "stats": json.loads(results.read_text())["report"],
        "map": (root / "route.txt").read_text().splitlines(),
        "route": json.loads((root / "mission.json").read_text()),
    }
    (root / "replay.html").write_text(PAGE.replace("DATA", json.dumps(data, allow_nan=False)))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
