"""Run an exported desktop request only in the private PX4 simulator."""

import argparse
import json
from pathlib import Path

import cv2

from run import run

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ["px4", "reader", "new_output", "request"]:
        p.add_argument(k, type=Path)
    args = p.parse_args()
    if not args.request.is_file() or args.request.stat().st_size > 8192:
        p.error("choose a small route JSON")
    request = json.loads(args.request.read_text())
    cv2.setNumThreads(2)
    run(args.px4.resolve(), args.reader.resolve(), args.new_output.resolve(), "survey-plan", request)
