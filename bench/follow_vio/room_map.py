"""Offline stereo evidence in the gravity-aligned Basalt frame. Blank means unknown."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from trail import Poses, pose_matrix


def rectifier(cal):
    size, other = cal["resolution"]
    if size != other or cal["cam_time_offset_ns"] != 0:
        raise ValueError("requires matching sizes and already time-aligned poses")
    size = tuple(size)
    left, right = map(pose_matrix, cal["T_imu_cam"])
    lr = np.linalg.inv(right) @ left
    K = []
    for model in cal["intrinsics"]:
        if model["camera_type"] != "pinhole":
            raise ValueError("requires undistorted pinhole inputs")
        k = model["intrinsics"]
        K.append(np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0., 0., 1.]]))
    r0, r1, p0, p1, Q, *_ = cv2.stereoRectify(
        K[0], None, K[1], None, size, lr[:3,:3], lr[:3,3],
        flags=cv2.CALIB_ZERO_DISPARITY, alpha=0)
    if p1[0,3] >= 0:
        raise ValueError("expected horizontal left/right pair")
    maps = [cv2.initUndistortRectifyMap(k, None, r, p, size, cv2.CV_32FC1)
            for k, r, p in zip(K, [r0,r1], [p0,p1])]
    return maps, Q, r0, left


def observations(dataset, run, poses, stride):
    raw = (dataset/"basalt_calib.json").read_bytes()
    if raw != (run/"basalt_calib.json").read_bytes():
        raise ValueError("calibration mismatch")
    maps, Q, r0, left = rectifier(json.loads(raw)["value0"])
    cams = []
    for camera in ["cam0","cam1"]:
        path = dataset/"mav0"/camera
        with (path/"data.csv").open() as f:
            cams.append({int(t):path/"data"/name for t,name in csv.reader(f) if not t.startswith("#")})
    matcher = cv2.StereoSGBM_create(0,96,5,P1=200,P2=800,uniquenessRatio=12,
                                  disp12MaxDiff=1,speckleWindowSize=80,speckleRange=2)
    for t, pose in zip(poses.times[::stride], poses.matrices[::stride]):
        images = []
        for frames, transform in zip(cams, maps):
            image = cv2.imread(str(frames[t]), cv2.IMREAD_GRAYSCALE)
            if image is None or image.shape != transform[0].shape:
                raise ValueError("missing or wrong-sized stereo image")
            images.append(cv2.remap(image, *transform, cv2.INTER_LINEAR))
        disparity = matcher.compute(*images).astype(np.float32)/16
        points = cv2.reprojectImageTo3D(disparity, Q)[::4,::4]
        valid = (points[:,:,2] >= .5) & (points[:,:,2] <= 5.)
        camera = pose @ left
        yield (points[valid] @ r0) @ camera[:3,:3].T + camera[:3,3]


def draw(cells, path, output):
    extent = max(3, int(np.ceil(max(abs(path).max(),abs(cells[:,:2]).max())+.6)))
    scale = 420/extent
    canvas = np.full((1040,960,3), (42,29,20), np.uint8)

    def pixel(xy):
        return tuple(np.rint([480,540]+np.asarray(xy)*[scale,-scale]).astype(int))

    def label(s, xy, size=.59):
        cv2.putText(canvas,s,xy,cv2.FONT_HERSHEY_SIMPLEX,size,(238,238,235),1,cv2.LINE_AA)

    label("OAK   /   Handheld room replay", (50,48), .97)
    label("Stereo returns within 0.65 m of start height   |   1 m grid   |   +Y up", (50,85))
    for i in range(-extent,extent+1):
        for u,v in [((i,-extent),(i,extent)),((-extent,i),(extent,i))]:
            cv2.line(canvas,pixel(u),pixel(v),(65,53,43),1)
    for x,y,n in cells:
        color = tuple(int(c) for c in np.array([211,219,77])*min(1.,.38+n/25))
        cv2.circle(canvas,pixel([x,y]),max(1,round(.025*scale)),color,-1)
    trail = np.array([pixel(p) for p in path],np.int32)
    cv2.polylines(canvas,[trail],False,(46,165,255),2,cv2.LINE_AA)
    for pt, name, offset in [(trail[0],"Start",[16,4]),(trail[-1],"End",[-68,24])]:
        cv2.circle(canvas,pt,5,(255,255,255),-1)
        xy = tuple(pt+offset)
        cv2.putText(canvas,name,xy,cv2.FONT_HERSHEY_SIMPLEX,.59,(42,29,20),5,cv2.LINE_AA)
        label(name,xy)
    label("Teal = repeated returns    /    Gold = VIO path    /    Blank = unknown", (50,1007))
    if not cv2.imwrite(str(output),canvas):
        raise IOError("cannot save map")


def build(dataset, run):
    poses, pairs, assumptions = Poses.read(run)
    cells = Counter()
    origin = poses.matrices[0][:3,3]
    for count, xyz in enumerate(observations(dataset, run, poses, 15), 1):
        local = xyz-origin
        xy = local[abs(local[:,2]) <= .65,:2]
        cells.update(set(map(tuple, np.rint(xy/.05).astype(int))))
    data = np.array([(x*.05,y*.05,n) for (x,y),n in sorted(cells.items()) if n>=3])
    if not len(data):
        raise ValueError("no repeated observations")
    np.savetxt(run/"returns.csv",data,header="x_m,y_m,frames",fmt="%.2f,%.2f,%d",comments="")
    path = np.array([p[:2,3]-origin[:2] for p in poses.matrices])
    draw(data, path, run/"room.png")
    return dict(poses.stats(pairs,assumptions),sampled_pairs=count,repeated_cells=len(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset",type=Path)
    parser.add_argument("run",type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.dataset,args.run), indent=2))
