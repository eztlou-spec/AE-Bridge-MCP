# 3ds Max bridge (experimental)

Python bridge for 3ds Max 2023+ (pymxs). The source is `src/ae_bridge/hosts/max_bridge.py` plus the shared runtime `aebridge_host.py`.
`ae-bridge install 3dsmax` writes `scripts\startup\aebridge_startup.ms` and a `scripts\aebridge\` folder in the user's
3ds Max folder. Requests run on the main thread through a Qt timer, and every change is one undo step.
Not yet run in 3ds Max.
