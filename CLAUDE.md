# Lecture Safe

Before changing this project, read and follow **AGENTS.md**, then read **DEVELOPMENT.md** and **README.md**. AGENTS.md is the shared source of development and recording-safety rules for all coding agents.

This is a Python standard-library local application with a Korean browser dashboard. FFmpeg/ffprobe are external dependencies. Do not stop a running recording conversion to reload code. Do not commit user media, runtime state, tokens, private paths, generated reports or screenshots.

Use the existing tests and preserve compatibility with persisted queues. Report which tests actually ran and whether hardware encoders were tested on physical devices.
