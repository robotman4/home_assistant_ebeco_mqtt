# Photos

The docs reference these names. Rename your pictures to match, or edit `docs/hardware.md`.

| File               | Shows                                       |
|--------------------|---------------------------------------------|
| `card-front.jpg`   | EB-Connect card, component side             |
| `card-back.jpg`    | EB-Connect card, contact side               |
| `adapter-pads.jpg` | Cut SD adapter with pad numbers             |
| `wiring.jpg`       | Adapter wired to the CP2102                 |

Strip metadata (GPS, camera, timestamps) before committing:

```bash
brew install exiftool
exiftool -all= -overwrite_original photos/*.jpg
exiftool photos/*.jpg | grep -i -E 'gps|date|model'   # should print nothing
```
