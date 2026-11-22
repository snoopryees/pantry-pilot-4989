---
title: Pantry Pilot receipt reader
emoji: 🧾
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Pantry Pilot receipt reader

The Donut receipt reader from [Pantry Pilot](https://github.com/snoopryees/pantry-pilot-4989) as a
small web service. The app's API sends it a cropped receipt photo (`POST /read`, header
`X-Reader-Token`) and gets back the item lines, the printed date and the item count. `GET /` says
whether the model has loaded.

Made by `ml/receipt_reader/space/publish.py` in the Pantry Pilot repo: change the files there, not
here, and publish again.
