# How Rainbows Form: design

Author: pauljor. See [requirements](requirements.md).

**Changed after review (2026-12-14):** the look is now animated chalkboard motion graphics (visual
style `chalkboard`), and the music is "Investigations" by Kevin MacLeod (CC BY 3.0). This replaces
D2, the flat colours under Look, and the piano under Sound and Assets. The storyboard page still shows
the first design.

## Creative direction

| | Choice | Why | Rejected |
| --- | --- | --- | --- |
| D1 video type | `educational` | explains one idea | `documentary`: slower, built around events |
| D2 visual style | `minimalist` | flat diagrams keep their true colors (no color grade) | `2d-animation`: its `vivid` grade would shift the diagram colors |
| D3 storytelling | `documentary-narration` | plain statements of fact | `step-by-step`: numbered instructions, wrong for a phenomenon |
| D4 structure | `hook-explain-conclude` | question, mechanism, where to see it | `three-act`: no conflict to resolve |
| D5 pacing | `medium` | scenes under 9 s | `slow`: would overrun 60 s |
| D6 base | preset `laptop-lite` | supplied pictures and music, Kokoro voice | `example-educational`: expects AI picture generation |

Tone: curious and calm. No intro or outro card, so the hook starts at once (D7).

## Structure

| Beat | Scenes | About | The viewer gets |
| --- | --- | --- | --- |
| Hook | 1 | 0 to 5 s | the question |
| Explanation | 2 to 6 | 5 to 37 s | light, bend, split, bounce, angle |
| Example | 7, 8 | 37 to 51 s | how drops make an arc, where to look |
| Conclusion | 9 | 51 to 59 s | it is a circle |

## Look

- One photo (scene 1), then eight diagrams on the same dark blue background (`#0f1b2d`).
- White light drawn white; red `#ff4d4d` and violet `#a970ff`, each also labelled in text.
- One raindrop drawing reused in scenes 3 to 6, so only the ray changes.
- Sun on the left in every diagram, so light travels left to right.
- Captions: `classic`, bottom. Keep the bottom 25% and a 5% edge free of labels.
- Camera: slow zoom on the photo, `static` on diagrams so labels are not cropped. Fade between scenes.

## Geometry the diagrams must get right

- The ray bends toward the center line on entering, reflects once at the back, bends again leaving.
- It leaves back toward the sun's side, heading downward to the observer.
- Red leaves at about 42 degrees from the incoming sunlight's direction, violet at about 40.
- So from one observer, red comes from higher drops and is on the outside of the arc.
- The arc is centered on the point opposite the sun (the shadow of your head).

## Sound

Kokoro voice `af_heart` at speed 0.9. Each scene has a `hold` in [script.json](script.json) that
leaves about 1.5 s after the speech to read the diagram (at normal speed the video ran only 42 s). Quiet piano (CC0), ducked under speech. One built-in
`chime` as the arc completes in scene 7. No other effects.

## Production approach

| Job | Provider | Note |
| --- | --- | --- |
| Script | `manual` | from [script.json](script.json) |
| Pictures | `library` | files in `projects/<id>/inputs` |
| Diagrams | drawn as HTML/SVG, captured with headless Edge | local, original, no AI image model |
| Voice | `kokoro` | installed |
| Music | `library` | `inputs/music.ogg` |
| Effects | `synth` | built in |
| Editing | `ffmpeg` | **not found today**: install first (task 0.1) |

Differs from defaults: 1080p (default 720p), pictures as images, no AI video.
Fallbacks: if the photo is refused or unsuitable, scene 1 becomes a ninth diagram.

## Claims and sources

| Claim | Scene | Source | Status |
| --- | --- | --- | --- |
| Sunlight is a mix of colors | 1, 2 | [USGS](https://www.usgs.gov/water-science-school/science/rainbows-water-and-light) | verified |
| Light slows and bends entering a drop | 3 | [Met Office](https://www.metoffice.gov.uk/weather/learn-about/weather/optical-effects/rainbows) | verified |
| Colors bend by different amounts | 4 | [USGS](https://www.usgs.gov/water-science-school/science/rainbows-water-and-light) | verified |
| Reflects inside, bends again on exit | 5 | [NWS Flagstaff](https://www.weather.gov/fgz/Rainbow) | verified |
| Red at about 42 degrees | 6 | [NWS Flagstaff](https://www.weather.gov/fgz/Rainbow) | verified |
| Violet at about 40 degrees | 6 | [UNSW Physics](https://animations.physics.unsw.edu.au/jw/light/chromatic_dispersion_rainbows_Alexanders_dark_band.htm) (range 40 to 42) | verified from a search summary; page not opened |
| Each color comes from different drops | 7 | [Mental Floss](https://www.mentalfloss.com/article/652449/why-no-two-people-see-same-rainbow), and follows from the angles | secondary source only |
| Sun behind you, rain in front | 8 | [Met Office](https://www.metoffice.gov.uk/weather/learn-about/weather/optical-effects/rainbows) | verified |
| A rainbow is a circle, sometimes seen whole from a plane | 9 | [Met Office](https://www.metoffice.gov.uk/weather/learn-about/weather/optical-effects/rainbows) | verified |

## Assets and licences

| Asset | Origin | Licence |
| --- | --- | --- |
| Scene 1 photo, first choice | [Thomas Bresson, rainbow over Belfort](https://commons.wikimedia.org/wiki/File:2014-08-03_20-47-12_arc-en-ciel-belfort.jpg), 4288x2848 | CC BY 3.0 (credit required) |
| Scene 1 photo, fallback | [Mattsjc, rainbow over field](https://commons.wikimedia.org/wiki/File:Rainbow_over_field_near_Blue_Basin_Unit_of_John_Day_Fossil_Beds_National_Monument.jpg), 4032x3024 | CC BY 4.0 (credit required) |
| Scenes 2 to 9 | drawn for this video | own work |
| Music | [Gymnopedie No. 1, Teknopazzo](https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg), already in `projects/the-history-of-artificial-intell-f8181a/inputs` | CC0 |
| Voice | Kokoro-82M, synthetic | Apache 2.0 model |
| Caption font | Arial, on this Windows machine | system font |

The photos have not been viewed, so their framing is unchecked. Do not use the Commons file
titled "Full circle rainbow ... Hoi An": its description says it is a 22-degree halo around the
sun, not a rainbow. Scene 9 is a diagram instead.

## Risks

- R1: FFmpeg is missing, so nothing can render until it is installed.
- R2: Cropping the photo to 16:9 may cut the arc. Check it; use the fallback or a diagram.
- R3: A wrong angle or color order in a diagram teaches something false. Checked in task 2.2.
- R4: Speech rate is an estimate (57 to 61 s at 120 to 130 words a minute). Faster speech gives
  about 52 s; if under 54 s, lower `voice_speed` to 0.95.
- R5: The voice may read "42" oddly. Listen; spell it out if so.
