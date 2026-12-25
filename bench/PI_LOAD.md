# Raspberry Pi 5 load test

Question: can this Pi run detection, re-ID and VIO together without losing people or slowing the operator's click?
Nobody has measured that yet. VIO alone on a Pi 5 gave 1,798 poses from 1,800 pairs with a 54 ms p95 delay.

**Bench only.** Propellers off, vehicle battery out, FC Ethernet unplugged, booth bridge stopped. The tool refuses to run while
`booth_yaw_bridge.py` or another sender is running. The installed booth build is not changed: the research build lives in its own folder and
the installed service is only paused.

## Prepare once, on the Pi

```sh
unzip -q GARUDA-Pi-Load-*.zip -d ~ && mv ~/GARUDA-Pi-Load-* ~/garuda-research
ls ~/garuda-sdk-deploy/models/yolo26m.hef ~/garuda-sdk-deploy/models/osnet_x1_0.hef     # both must exist
```

`osnet_x1_0.hef` missing: `cd ~/garuda-sdk-deploy && bash models/fetch_osnet_h10.sh`. Runs 1 and 2 need nothing else. Run 3 also needs the OAK kit in
`~/chennai-oak`, a finished `hosts/pi5/vio/build_basalt.sh` (about 75 minutes) and one raw recording of at least 200 s:

```sh
cd ~/chennai-oak && bash hosts/pi5/vio/vio-session.sh record 200 load-test
```

Walk slowly with the camera in an empty room. The recording holds room images: keep it on the Pi and do not send it.

## Every run

Terminal 1, the research build in place of the installed one:

```sh
bash ~/booth/booth_fly.sh stop
sudo systemctl stop garuda-mono
cd ~/garuda-research && set -a && . ~/booth/garuda-mono.env && set +a
unset GARUDA_MONO_REID_HEF GARUDA_MONO_REID_BENCH_CROPS
# runs 2 and 3 only: re-ID, always charged for four people so that no crowd is needed
export GARUDA_MONO_REID_HEF=$HOME/garuda-sdk-deploy/models/osnet_x1_0.hef GARUDA_MONO_REID_BENCH_CROPS=4
python3 -u hosts/pi5/garuda_mono.py
```

Laptop: open `http://10.43.0.1:8098/demo` and leave it open, because the video stream is part of the load. One person stays in view and is
selected. Wait until the Pi is below 60 °C, then in terminal 2:

```sh
cd ~/garuda-research
python3 bench/pi_load.py run --seconds 180 --label "1 booth"            --out ~/pi-load/1
python3 bench/pi_load.py run --seconds 180 --label "2 booth + re-ID"    --out ~/pi-load/2
python3 bench/pi_load.py run --seconds 180 --label "3 booth + re-ID + VIO" --out ~/pi-load/3 -- \
  bash ~/chennai-oak/hosts/pi5/vio/vio-session.sh replay ~/garuda-vio/sessions/load-test load-3
```

Restart terminal 1 with the right settings before each run. During run 3, on the laptop (Python 3, from the unpacked folder):

```sh
python3 bench/pi_load.py click --base http://10.43.0.1:8098 --seconds 60 --out click.json
```

Afterwards stop terminal 1 with Ctrl+C and bring the installed build back: `sudo systemctl start garuda-mono`.

## Read the result

`python3 bench/pi_load.py report ~/pi-load/1 ~/pi-load/2 ~/pi-load/3`

| Number | Meaning |
|---|---|
| Gaps over 0.3 s | The camera takes each one for a lost person and waits for a click. Anything above 0 in run 1 is a problem today |
| Result age p95 | Vehicle commands older than 400 ms are refused by the camera itself |
| `over_700_ms` in click.json | Clicks at the worst moment that would answer CLICK NOT ACCEPTED. Should be 0 |
| Throttled | Anything but `no`: fix supply or cooling and repeat. The other numbers of that run do not count |
| Second workload | Poses out of pairs, p95 delay and dropped frames. "Ended after" means the load was missing for the rest of the run |

Do each run three times. One run cannot separate a change from chance.

Known limits: the replay reads images from the card, which costs a little more than a live camera. The runs use the camera and stereo settings in
`~/booth/garuda-mono.env`; write down which camera that was. The page may show the picture later than its data, and that delay is not included.

Send back the `load.json`, `summary.json`, `workload.log` and `click.json` files. They contain numbers only, no pictures and no re-ID vectors.
