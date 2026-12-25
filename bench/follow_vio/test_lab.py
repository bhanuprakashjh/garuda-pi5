from datetime import timedelta
import json
from threading import Condition
from types import SimpleNamespace

import numpy as np
import pytest

from demo import RIG, circle, sample, walk
from evidence import Selection, identity_summary, yaw_summary
from indoor import mission
from trail import Poses, Trail
from imu_stream import IMUHistory, drain_raw
from vio_record import Recorder
from oak_vio_convert import convert
from test_oak_vio_convert import calibration
from room_map import rectifier
import cv2


def observations():
    gate = Selection()
    poses, rows = [], []
    for i in range(4):
        state, obs = sample(i,np.zeros(2),0,np.array([3+i*.1,0]),gate)
        poses.append(state)
        rows.append(obs)
    poses.insert(0,dict(poses[0],t_ns=950000000))
    return poses,rows


def test_walk():
    result = walk()
    assert result["final_gap_m"] == pytest.approx(3,abs=.05)
    assert result["max_gap_m"] < 3.3 and result["final_yaw_deg"] > 40


def test_yaw_rate_and_slower_control():
    assert circle(.25)["lost_s"] is not None
    assert circle(.25,speed=.5)["lost_s"] is None
    assert circle(.35)["lost_s"] is None
    assert circle(.5)["peak_deg"] == circle(.35)["peak_deg"]


@pytest.mark.parametrize("changes",[
    dict(clear=False),dict(coasting=True),dict(ambiguous=True),dict(identity_confirmed=False),
    dict(id=8),dict(seq=0),dict(epoch="new"),dict(pixel=[float("nan"),0]),dict(decision_ns=0),
    dict(stereo={}),dict(stereo=None)])
def test_hold_latches_through_return(changes):
    states, rows = observations()
    poses, trail = Poses(states),Trail()
    np.testing.assert_allclose(trail.update(rows[0],poses,RIG)[1],[3,0])
    assert trail.update(dict(rows[1],**changes),poses,RIG)[2] is None
    assert trail.update(rows[2],poses,RIG)[0] == "selection required"
    assert trail.update(dict(rows[3],selected=True),poses,RIG)[0] == "trail"


@pytest.mark.parametrize("bad",[dict(preview_only=True),dict(measurement_qualified=False),
    dict(z_m=float("nan")),dict(pair_skew_ns=21000000),dict(depth_reference_frame="unverified"),
    dict(pair={"epoch":"sim","rgb_seq":9}),dict(calibration_id="other")])
def test_frame_and_depth_gates(bad):
    states, rows = observations()
    rows[0]["stereo"].update(bad)
    assert Trail().update(rows[0],Poses(states),RIG)[1] is None


def test_poses():
    states, rows = observations()
    for change in [dict(p=[2,0,0]),dict(delay_ms=None),dict(delay_ms=110)]:
        new = states.copy()
        new[1] = dict(states[1],**change)
        assert Trail().update(rows[0],Poses(new),RIG)[2] is None
    with pytest.raises(ValueError):
        Poses(states[::-1])
    assert Trail().update(dict(rows[0],initial_corridor_clear=False),Poses(states),RIG)[0]=="building path"


def person(tid=4,x=1):
    return dict(label="person",conf=.95,id=tid,box=[x,2,30,80],coasting=False)


def frame(i,emb=(1,0)):
    return dict(tracks=[person()],seq=i,t=i*.06,pinned=True,lock=4,emb={"4":emb})


@pytest.mark.parametrize("emb",[None,[0,1],[0,0],[float("nan"),0]])
def test_same_id_swap_or_missing(emb):
    g = Selection()
    assert g.check(frame(0),4)=="confirmed"
    assert g.check(frame(1,emb))!="confirmed"
    assert g.check(frame(2))=="selection required"


def test_operator_switch_is_distinct():
    new = dict(frame(2),tracks=[person(6)],lock=6,emb={"6":[0,1]})
    s = identity_summary([frame(1),new],{1:4,2:6})
    assert s["decisions"]=={"confirmed":2} and s["lock_embedding"]==2
    assert identity_summary([frame(1),new],{1:4})["decisions"]["selection changed"]==1


@pytest.mark.parametrize("x,reason",[(10,"crossing"),(60,"ambiguous")])
def test_crossing_or_lookalike(x,reason):
    g = Selection()
    g.check(frame(0),4)
    f = frame(1)
    f["tracks"].append(person(6,x))
    f["emb"]["6"]=[1,0]
    assert g.check(f)==reason


def test_yaw_log():
    r = dict(sent="1",state="TRACK",t="0",yaw_rel_deg="179.5",pi_yaw_rate="0.32",sent_yaw_rate="0.25")
    report = yaw_summary([r,dict(r,t=".05",yaw_rel_deg="-179.5"),dict(r,sent="0")])
    assert report["at_cap_with_excess_demand"]==2
    assert report["observed_abs_yaw_p95_deg_s"]==20


def test_navigation():
    room = [".......#......."]*7 + ["..............."]*5
    assert mission(room,(2,2),(12,2))["distance_m"]>2.5
    assert mission(room,(2,2),(12,2),20)["state"]=="hold"
    assert mission(room[:7]+[".......?......."]*5,(2,2),(12,2))["state"]=="no route"


def test_imu_deduplicates_and_bounds_work():
    owner = SimpleNamespace(condition=Condition(),imu_history=IMUHistory("a"))
    report = SimpleNamespace(sequence=1,x=1,y=2,z=3,getTimestamp=lambda:timedelta(seconds=1),
                             getTimestampDevice=lambda:timedelta(seconds=1))
    msg = SimpleNamespace(packets=[SimpleNamespace(acceleroMeter=report,gyroscope=report)])
    messages = [msg]*10
    drain_raw(SimpleNamespace(tryGet=messages.pop),owner)
    assert len(messages)==2 and owner.imu_history.next_id==2


def test_recording_roundtrip(tmp_path):
    raw = tmp_path/"capture"
    recorder = Recorder(raw,calibration(),duration_s=.6)
    frame = SimpleNamespace(getCvFrame=lambda:np.zeros((400,640),np.uint8))
    for i in range(12):
        for name in ("left","right","rgb"):
            recorder.frame(name,dict(seq=i,device_ns=50000000*i,host_ns=50000000*i+10,frame=frame))
    for i in range(240):
        report = SimpleNamespace(sequence=i,x=0,y=0,z=9.81,getTimestampDevice=lambda:timedelta(microseconds=i*2500))
        recorder.imu("accel",report)
        recorder.imu("gyro",report)
    assert recorder.finish()["complete"]
    assert len((raw/"rgb.jsonl").read_text().splitlines())==12
    converted = tmp_path/"euroc"
    assert convert(raw,converted,cv2)["pairs"]==12
    calib = json.loads((converted/"basalt_calib.json").read_text())["value0"]
    _,Q,_,_ = rectifier(calib)
    point = Q @ [320,200,11.25,1]
    assert point[2]/point[3]==pytest.approx(3.,abs=.01)


def test_incomplete_capture(tmp_path):
    raw = tmp_path/"capture"
    assert not Recorder(raw,calibration()).finish(interrupted=True)["complete"]
    with pytest.raises(ValueError,match="incomplete"):
        convert(raw,tmp_path/"converted",cv2)


def test_camera_and_detector_clocks():
    from mono_record import frame_record
    from alignment import associations
    st = dict(pair=dict(epoch="one",rgb_seq=11),status="ok",calibration_id="abc",preview_only=True)
    row = frame_record(301,20.,7,True,[],st,{}, {},capture_ns=20000000000)
    rgb = [dict(seq=11,host_ns=20000000000,device_ns=15000000000)]
    def report(epoch="one",t=14990000000):
        return associations([row],rgb,epoch,"abc",[t],0)
    assert report()["preview_depth"]==1
    assert report("two")["unmatched_camera"]==1
    assert report(t=15000000001)["no_close_pose"]==1
    row["oak"]["capture_ns"] -= 1
    assert report()["unmatched_camera"]==1


@pytest.mark.parametrize("offset_ms", [-10,0,10])
def test_15hz_alignment_and_causality(offset_ms):
    from alignment import associations, bracket, offline_pose
    times = [round(i*1e9/15) for i in range(63)]
    poses = Poses(dict(t_ns=t,p=[t/1e9,0,0],q=[0,0,np.sin(t/2e9),np.cos(t/2e9)],
                       delay_ms=54) for t in times)
    rgb = [dict(seq=i,host_ns=t+10,device_ns=t+offset_ms*1000000) for i,t in enumerate(times) if 2<=i<=61]
    frames = [dict(oak=dict(epoch="a",calibration_id="c",rgb_seq=r["seq"],capture_ns=r["host_ns"]),
                   stereo=dict(status="ok")) for r in rgb]
    counts = associations(frames,rgb,"a","c",times,0,poses)
    assert counts["associated"] == counts["bracketed" if offset_ms else "exact"] == 60
    stamp = rgb[3]["device_ns"]
    T = offline_pose(poses,bracket(times,stamp,poses.period))
    assert T[0,3] == pytest.approx(stamp/1e9)
    assert T[0,0] == pytest.approx(np.cos(stamp/1e9))
    # The real-time path must stay causal even with a later sample available.
    assert poses.at(stamp,stamp+90_000_000)[0,3] == max(t for t in times if t<=stamp)/1e9


def test_no_interpolation_across_drop_or_jump():
    from alignment import bracket, offline_pose
    assert bracket([0,133333334],50000000,66666667) is None
    assert bracket([1,66666668],0,66666667) is None
    states,_ = observations()
    states[1]["p"] = [1.,0.,0.]
    with pytest.raises(ValueError,match="jump"):
        offline_pose(Poses(states),(0,1,.5))


@pytest.mark.parametrize("duration,skip,reason", [
    (30.,False,"coverage"),(.6,True,"sequence discontinuity")])
def test_recorder_rejects_short_or_discontinuous_stream(tmp_path,duration,skip,reason):
    r = Recorder(tmp_path/"capture",calibration(),duration_s=duration)
    image = np.zeros((4,4),np.uint8)
    for i in range(12):
        for name in ("left","right","rgb"):
            seq = i + int(skip and i>=4 and name=="left")
            r.frame(name,dict(seq=seq,device_ns=i*50000000,host_ns=i*50000000+100,
                              frame=SimpleNamespace(getCvFrame=lambda:image)))
    for i in range(60):
        for name in ("gyro","accel"):
            report = SimpleNamespace(sequence=i,x=0,y=0,z=9.81,
                                     getTimestampDevice=lambda:timedelta(milliseconds=i*10))
            r.imu(name,report)
    published = []
    thread = r.finish_async(published.append)
    thread.join(4.)
    assert len(published)==1 and not published[0]["complete"]
    assert reason in published[0]["error"]
    assert json.loads(r.summary.read_text())==published[0]


@pytest.mark.parametrize("error", [.025,.05,.075,.1])
def test_stationary_depth_wobble_does_not_create_a_fake_turnaround(error):
    trail, gate = Trail(), Selection()
    prev = dict(t_ns=933333333,p=[0,0,0],q=[0,0,0,1],delay_ms=54)
    for i in range(151):
        pose, obs = sample(i,np.zeros(2),0.,np.array([3.,0.]),gate)
        obs["stereo"]["z_m"] += error*(-1 if i%2 else 1)
        reason, point, goal = trail.update(obs,Poses([prev,pose]),RIG)
        assert reason == "trail" and np.linalg.norm(goal) <= error+1e-6
        assert len(trail.path) <= 3
        prev = pose


def test_real_reversal_still_holds():
    trail, gate = Trail(), Selection()
    prev = dict(t_ns=933333333,p=[0,0,0],q=[0,0,0,1],delay_ms=54)
    for i in range(35):
        x = 3+.1*min(i,40-i)
        pose, obs = sample(i,np.zeros(2),0.,np.array([x,0.]),gate)
        reason, _, goal = trail.update(obs,Poses([prev,pose]),RIG)
        if reason=="folded path":
            assert i>20 and goal is None and not trail.path
            return
        prev = pose
    pytest.fail("reversal did not invalidate the trail")


@pytest.mark.parametrize("fault",[dict(clear=False),dict(ambiguous=True),dict(stereo=None),
                                  dict(identity_confirmed=False),dict(coasting=True),dict(decision_ns=0)])
def test_closed_loop_flushes_queued_goals_on_hold(fault):
    result = walk(fault)
    assert result["simulated_m"] > 0
    assert result["held_since"] == 90 and result["travel_after_hold_m"] == 0


@pytest.mark.parametrize("direction", [-1,1])
def test_booth_fast_exit_holds_last_heading_and_xyz_until_confirmed(direction):
    from booth_yaw_bridge import BoothYaw
    from live_onboard import validate
    ctl = BoothYaw(yaw_limit_deg=None,max_yaw_rate=.25)
    fc = dict(offboard=True,armed=True,x=1.,y=2.,z=-1.,yaw=0.)
    frame = dict(frame_seq=1,frame_epoch="e",instance="pi")
    identity = dict(frame,target=7,confirmed=True,state="tracking")
    snapshot = dict(frame=dict(seq=1,epoch="e"),lock=dict(id=7,coasting=False),
                    tracks=[dict(id=7,label="person",conf=.9,coasting=False)],
                    stats=dict(instance="pi",identity=identity,
                               capabilities=dict(mount="vehicle",camera="oak",distance_source="stereo")),
                    onboard=dict(frame,valid=True,transmit=False,target_id=7,yaw_rate=.5*direction,
                                 forward_vel=.3,vertical_vel=0.,range_source="stereo",range_m=3.))
    command, _ = validate(snapshot,50,50)
    for i in range(11):
        last = ctl.step(i/20,fc,command)
    assert last["yaw_rate"] == pytest.approx(.25*direction)
    snapshot["lock"]["coasting"] = True
    cmd, _ = validate(snapshot,50,50)
    assert cmd is None
    # The entry position and last commanded heading stay fixed through a 10 s absence.
    for i in range(11,211):
        held = ctl.step(i/20,fc,cmd)
        assert held["yaw"] == last["yaw"] and held["yaw_rate"] == 0
        assert (held["x"],held["y"],held["z"]) == (1.,2.,-1.)
    snapshot["lock"]["coasting"] = False
    identity.update(confirmed=False,state="ambiguous")
    assert validate(snapshot,50,50)[0] is None
    identity.update(confirmed=True,state="tracking")
    assert ctl.step(10.55,fc,validate(snapshot,50,50)[0])["yaw_rate"]*direction > 0
