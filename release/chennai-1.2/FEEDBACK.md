# Chennai evaluation 1.2 · private test return

Copy this file to your own results folder and fill in the blanks. Use short codes. Do not put a completed copy on GitHub. Return it privately to the project owner with the approved JSON files. Use one folder per site and test batch.

```text
CHN01-batch01/
  Bench/
    Pi-summary.json
    Laptop-summary.json
  Desktop/
    [your own browser test reports].json
  Observations/
    FEEDBACK.md
    [venue logs and optional simulator requests].json
```

Omit unavailable files and describe why. Use a new attempt ID for each retry. Preserve failed runs. Keep the full local logs on site.

## Session

- Site code, batch ID, date and time zone —
- Kit version and ZIP checksum verified —
- Desktop OS and browser version —
- Pi 5 RAM, OS, cooling, bench power and storage type —
- Camera model, input mode, detector and ReID model versions —
- Hailo runtime, OAK Python and Basalt versions if used —
- Service states before and after the test, normal preview restored —
- Anything missing, skipped or changed since the previous batch —
- Did the page refuse a click, and what did it say —

## Results by attempt

Use a separate row for every attempt. Mark a run incomplete if observations, selection, timing or replay coverage are missing. Include the step that failed and any review flags. For a crossing, describe who was selected using A or B and whether the box moved to a different person.

| Attempt ID | Expected result | Observed result and approximate time | Flags or problem | Related report ID or next attempt |
|---|---|---|---|---|
| | | | | |

## Reproduction

1. Which page, test card or workload was open?
2. What sequence led to the problem? Include approximate timing and the number of people in view.
3. Did the selection hold, disappear, ask for confirmation or switch people?
4. Did the problem repeat after a fresh attempt? What changed?
5. What would you like the next simulator run to cover?

Review summaries and notes before sharing. Remove names, faces, locations, network details, serial numbers and unneeded free text. Keep raw recordings, floor plans, full logs and configuration files local. If a capture would help, describe it here so a separate private transfer can be arranged with the necessary consent.
