"""Point vehicle and discrete occupancy grid for offline GPS-free route experiments."""
from collections import deque
import json
import numpy as np

from trail import Poses


def plan(grid, start, goal, margin=1):
    """Breadth-first search. Only explicit '.' cells are clear. Inflate unknown and walls."""
    h,w = len(grid),len(grid[0])
    if margin < 0 or any(len(r)!=w for r in grid):
        raise ValueError("invalid grid")
    allowed = {(x,y) for y in range(margin,h-margin) for x in range(margin,w-margin)
               if all(grid[j][i]=="." for j in range(y-margin,y+margin+1)
                      for i in range(x-margin,x+margin+1))}
    if start not in allowed or goal not in allowed:
        return []
    frontier, previous = deque([start]), {start:None}
    while frontier:
        cell = frontier.popleft()
        if cell == goal:
            route = []
            while cell is not None:
                route.append(cell)
                cell = previous[cell]
            return route[::-1]
        x,y = cell
        for n in ((x+1,y),(x,y+1),(x-1,y),(x,y-1)):
            if n in allowed and n not in previous:
                previous[n] = cell
                frontier.append(n)
    return []


def mission(grid, start, goal, dropout=None):
    """Perfect simulated local poses. A sensor outage terminates the trial."""
    route = plan(grid,start,goal)
    if not route:
        return dict(state="no route",distance_m=0)
    p = np.array(start)*.25
    distance = 0.
    def pose(t):
        return dict(t_ns=t, p=[*p,0.], q=[0.,0.,0.,1.], delay_ms=54)
    prev = pose(0)
    tick = 0
    for cell in route[1:]:
        for _ in range(5):
            tick += 1
            t = tick*50_000_000
            current = pose(t)
            if tick==dropout:
                current["delay_ms"] = 400
            try:
                observed = Poses([prev,current]).at(t,t+90_000_000)[:2,3]
            except ValueError as e:
                return dict(state="hold",reason=str(e),distance_m=round(distance,2))
            delta = np.array(cell)*.25-observed
            move = delta*min(1.,.05/max(1e-9,np.linalg.norm(delta)))
            p += move
            distance += float(np.linalg.norm(move))
            prev = current
    return dict(state="arrived",distance_m=round(distance,2),goal_cell=goal)


if __name__ == "__main__":
    room = [".......#......."]*7 + ["..............."]*5
    closed = room[:7]+[".......?......."]*5
    for grid,fault in [(room,None),(room,20),(closed,None)]:
        print(json.dumps(mission(grid,(2,2),(12,2),fault)))
