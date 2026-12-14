# How Rainbows Form: requirements

Author: pauljor. Status: Draft.
Files: [design](design.md), [script](script.json), [tasks](tasks.md), [estimate](estimate.md),
[storyboard](how-rainbows-form-storyboard.html), [overview](README.md)

Source: the request "a 60-second explainer on how rainbows form".

## Purpose

A short explainer that shows why a rainbow appears. No video, script or artwork exists for it yet.

## Audience and platform

Curious beginners, about age 10 and up, with no physics. Landscape video for YouTube, a
classroom or a website (default, see OQ1).

## Core message

Raindrops bend and reflect sunlight, splitting it into colors that reach your eye at different angles.

## Non-goals

- NG1: No maths or ray equations.
- NG2: No double rainbows, fogbows or moonbows.
- NG3: No uploading or publishing. The result is a local file.

## Viewer stories

- VS1: As a viewer, I want to know where the colors come from.
- VS2: As a viewer, I want to see what happens inside one raindrop.
- VS3: As a viewer, I want to know where to look for a rainbow.

## Functional requirements

- FR1: The video SHALL open with a question about rainbows within the first 5 seconds. (source: "explainer")
- FR2: It SHALL explain that white light is a mix of colors. (source: "how rainbows form")
- FR3: It SHALL show refraction, color separation and reflection inside a raindrop, in that order. (source: "how rainbows form")
- FR4: It SHALL explain why the colors form an arc, with red at about 42 degrees. (source: "how rainbows form")
- FR5: It SHALL say where to stand to see one. (source: "how rainbows form": sun and rain are needed)
- FR6: It SHALL end by saying a rainbow is really a circle. (source: "how rainbows form": its shape)
- FR7: Narration in English with captions burned in, matching the speech.
- FR8: Every diagram SHALL be original and scientifically correct in its geometry.

## Delivery specification

| Item | Value |
| --- | --- |
| Length | 60 s, accepted 54 to 66 s |
| Picture | 16:9, 1920x1080, 30 fps |
| File | MP4 (H.264, AAC), with caption files |
| Loudness | -16 LUFS (the studio default) |

## Constraints

- NFR1: No paid services or credits. Local tools only (project rule).
- NFR2: Runs on this laptop, with no NVIDIA GPU: no AI picture or video generation.
- NFR3: Every picture and sound has a known licence, listed in `credits.md`.
- NFR4: Captions readable on a phone; diagrams do not rely on color alone (red and violet are labelled).
- NFR5: No mock output is delivered as the video.

## Acceptance criteria

| AC | Given / when / then | FR | Checked by |
| --- | --- | --- | --- |
| AC1 | Playing from the start, a question is heard within 5 s | FR1 | watching |
| AC2 | At the end of scene 2 the viewer has been told white light is a mix | FR2 | watching |
| AC3 | Scenes 3 to 5 show bend, split, bounce and exit in order | FR3, FR8 | watching against design.md |
| AC4 | Scenes 6 and 7 show red at 42 and violet at 40, with red on the outside of the arc | FR4, FR8 | watching |
| AC5 | Scene 8 shows the sun behind the observer and rain in front | FR5 | watching |
| AC6 | Scene 9 shows a full circle | FR6 | watching |
| AC7 | Captions match the words and cover no label | FR7, NFR4 | watching, QA report |
| AC8 | The file is 54 to 66 s, 1920x1080, with no `_MOCK` in its name, and QA passes | NFR5 | QA report |
| AC9 | `credits.md` lists every supplied picture and the music | NFR3 | reading it |

## Source trace

| From the request | FRs | Scenes | Tasks |
| --- | --- | --- | --- |
| "60-second" | delivery specification | all | 1.2, 3.2, 4.1 |
| "explainer" | FR1, FR7 | 1, all | 1.1, 3.1 |
| "how rainbows form" | FR2 to FR6, FR8 | 2 to 9 | 2.1 to 2.4 |

## Open questions

| OQ | Question | Default taken | Blocks |
| --- | --- | --- | --- |
| OQ1 | Where will it be shown? | 16:9, general audience | diagrams (2.1) |
| OQ2 | May one openly licensed photo be downloaded? | Yes, asked again at task 2.3 | scene 1 |
| OQ3 | Narrator voice? | `af_heart`, US English | narration |
| OQ4 | Music? | The CC0 Gymnopédie No. 1 already used in this project | task 2.4 |

## Out of scope (not planned)

- Double rainbows and Alexander's dark band: a natural follow-up.
- A vertical cut for Shorts: came up as a platform option.
- Why raindrops are not teardrop-shaped: common myth, not needed to explain the rainbow.
- Thumbnail and translations: not asked for.
