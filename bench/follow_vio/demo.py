"""Closed-loop synthetic walking and fast azimuth tests. All vehicle state is in memory."""
import json
import math
import sys
from collections import deque

import numpy as np

from trail import Poses, Trail, ROOT, POSE_KEYS
from vio_calibration import quaternion
from evidence import Selection

sys.path[:0] = [str(ROOT/"booth"), str(ROOT/"services"/"garuda-follow")]
from booth_yaw_bridge import BoothYaw, RATE_HZ, wrap
from onboard_command import OnboardFollower
sys.path.insert(0,str(ROOT/"hosts"/"pi5"))
from oak_stereo_state import measure_entry


# Optical right, down, forward in the virtual body's forward, left, up coordinates.
ROT = [[0,0,1],[-1,0,0],[0,-1,0]]
RIG = dict(epoch="sim", calibration_id="sim1", frame="rgb", model="undistorted_pinhole",
           resolution=[1280,720], intrinsics=[800,800,640,360],
           T_imu_camera=dict(zip(POSE_KEYS,[0,0,0,*quaternion(ROT)])))


def sample(i, position, yaw, walker, gate, *, tid=7, select=None, appearance=None):
    if select is None:
        select = i==0
    t = 1 + i/15
    stamp = round(t*1e9)
    xy = np.array([math.cos(yaw),math.sin(yaw)])
    delta = walker-position
    z = float(delta @ xy)
    if z <= 0:
        raise ValueError("behind camera")
    u = float(640 + 800*(delta @ [xy[1],-xy[0]])/z)
    box = [u-40,200,80,320]
    track = dict(id=tid,label="person",box=box,coasting=False,conf=.91)
    seen = dict(seq=i,t=t,lock=tid,pinned=True,tracks=[track],emb={str(tid):[1.,0.] if appearance is None else appearance})
    verified = gate.check(seen, tid if select else None)=="confirmed"
    state = dict(t_ns=stamp,p=[*position,0],q=[0,0,math.sin(yaw/2),math.cos(yaw/2)],delay_ms=54)
    # The image and truth metadata are synthetic. Use the booth torso estimator.
    mm = np.zeros((720,1280),np.uint16)
    mm[200:520,max(0,int(u-40)):max(0,int(u+40))] = round(z*1000)
    meta = dict(measurement_qualified=True,preview_only=False,calibration_id="sim1",
                depth_reference_frame="rgb",pair_id=i,pair_skew_ns=0)
    depth = measure_entry((mm,meta),("sim",i),box)
    obs = dict(id=tid,t_ns=stamp,decision_ns=stamp+90_000_000,seq=i,epoch="sim",
               initial_corridor_clear=True,selected=select,coasting=False,ambiguous=False,clear=True,
               pixel=[u,360],identity_confirmed=verified,stereo=depth)
    return state, obs


def walk(fault=None):
    """Inject one bad observation at frame 90 to check that queued goals are discarded."""
    position = np.zeros(2)
    yaw, distance = 0.,0.
    trail, gate = Trail(), Selection()
    pending = deque()
    history = [dict(t_ns=933333333,p=[0,0,0],q=[0,0,0,1],delay_ms=54)]
    gaps, held_since = [], None
    hold_distance = None
    for i in range(15*19):
        s = min(i/15,14.)
        bend = max(0.,s-5.)/9.
        walker = np.array([3+min(s,5.)+9*math.sin(bend),9*(1-math.cos(bend))])
        state, obs = sample(i,position,yaw,walker,gate)
        history = [history[-1],state]
        if i == 90 and fault:
            obs.update(fault)
        reason, point, goal = trail.update(obs,Poses(history),RIG)
        if point is None or reason == "folded path":
            pending.clear()
            if held_since is None:
                held_since, hold_distance = i, distance
            gaps.append(float(np.linalg.norm(position-walker)))
            continue
        pending.append((obs["decision_ns"],point,goal))
        if pending[0][0] > state["t_ns"]:
            continue
        _,point,goal = pending.popleft()
        delta = point-position
        yaw += np.clip(wrap(math.atan2(delta[1],delta[0])-yaw),-.25/15,.25/15)
        if goal is not None:
            move = goal-position
            amount = min(float(np.linalg.norm(move)),1.35/15)
            if amount:
                position += move*amount/np.linalg.norm(move)
                distance += amount
        gaps.append(float(np.linalg.norm(position-walker)))
    result = dict(simulated_m=round(distance,2),max_gap_m=round(max(gaps),2),
                final_gap_m=round(gaps[-1],2),final_yaw_deg=round(math.degrees(yaw),1))
    if held_since is not None:
        result.update(held_since=held_since, travel_after_hold_m=distance-hold_distance)
    return result


def circle(cap, speed=1.0, radius=3., duration=10.):
    """15 Hz vision, 100 ms latency, real booth logic, simple first-order heading response."""
    bridge = BoothYaw(yaw_limit_deg=None,max_yaw_rate=cap)
    follower = OnboardFollower()
    yaw, worst, above, frame = 0.,0.,0,0
    pending = deque()
    cmd = None
    for step in range(round(RATE_HZ*duration)):
        t = step/RATE_HZ
        error = speed/radius*t-yaw
        worst = max(worst,abs(error))
        if abs(error) >= math.atan(640/800):
            return dict(cap=cap, lost_s=t, peak_deg=round(math.degrees(worst),1),above=above)
        if t >= frame/15:
            u = 640+800*math.tan(error)
            target = dict(id=7,x=u-40,y=200,w=80,h=320,conf=.9,coasting=False)
            obs = dict(frame_w=1280,frame_h=720,age_ms=100,target=target,identity=True,range_source="none")
            pending.append((t+.1,follower.step(obs,t)))
            frame += 1
        while pending and pending[0][0] <= t+1e-9:
            _,cmd = pending.popleft()
            above += int(abs(cmd["yaw_rate"]) > cap)
        fc = dict(offboard=True, armed=True,x=0.,y=0.,z=-1.,yaw=wrap(yaw))
        out = bridge.step(t,fc,cmd)
        yaw += np.clip(3*wrap(out["yaw"]-yaw),-.7,.7)/RATE_HZ
    return dict(cap=cap,lost_s=None,peak_deg=round(math.degrees(worst),1),above=above)


if __name__ == "__main__":
    print(json.dumps(dict(walk=walk(),circle=[circle(r) for r in (.25,.35,.5)]),indent=2))
