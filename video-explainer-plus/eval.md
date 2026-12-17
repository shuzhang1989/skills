# Video Explainer Plus checks

Answer each check yes or no before delivering the final video. Fix any no first.

## Depth, storycraft, and comprehension

1. Does the opening 3 seconds pose a concrete question, tension, or number that reads clearly with the sound off?
2. Does the final chapter directly answer the opening question and state honest limits or tradeoffs?
3. Are every claim, number, formula, quote, and benchmark verified against the user's files or primary sources?
4. For videos over 2 minutes, does the film follow the four-layer ladder (broken naive intuition, mental model before jargon, deep mechanism plus at least one failure mode or ablation, and full synthesis)?
5. Is one concrete running example carried end-to-end across chapters, and does a Persistent Mental Model Map (`graphics/shared.js`) orient the viewer at chapter pivots?
6. Do both narration and on-screen labels match `Audience:` (`general` introduces concrete models before terms) with zero AI-slop phrasing and calibrated breathing pauses?
7. Is the video at or under `Max duration` (`600s` default) with calm pacing (`8 to 16s` typical scenes, `<= 28s` cap unless `long-take`)?

## Visual craft and audio

8. Does every chapter match its `Mode` (`motion`, `illustrated`, `3d`, or per-chapter `hybrid`) with full-frame visuals (60 to 85% of viewport) transforming every 2 to 3 seconds?
9. Do consecutive scenes vary shot scales (`map`, `wide`, `medium`, `closeup`, `cutaway`, `split`, `data`) with no repeated slide-deck or flat-table stretches?
10. Did a fresh-eyes check of `work/qa/overview.jpg`, `work/qa/opening.jpg`, `work/qa/chapter_transitions.jpg`, and every `work/qa/chapters/<cid>.jpg` pass with zero slide-like frames, generic clip art, or late-video quality drop?
11. Are all on-screen labels short (1 to 4 words), high-contrast, camera-facing in `3d`, and above the bottom caption band, with the Persistent Chapter HUD clear at the top?
12. Does the soundtrack evolve across chapters (`Music: synth:auto` or per-chapter moods) with clean chapter transitions and verified downloaded media/captures?

## QA, chapter markers, and review

13. Does `qa.py` pass all `13/13` checks (`duration_cap`, `motion_liveliness`, `visual_variety`, `pacing_rhythm`, loudness, sync, black frames, `hyperframes check` across all chapters with `errors=0`, AND Check #13 Voice Intelligibility ASR spot-check)?
14. Does `ffprobe -show_chapters` confirm embedded MP4 chapter markers match `## Chapters`, and for Chinese/CJK narration did `narrate.py` use `Voice: gemini:Orus` / `gemini:Leda` (never Kokoro)?
15. Were all chaptered browser review notes applied and acknowledged before the final render, is the video delivered via a Range-capable playable link (review console or HTTP Range-capable host), and did you ask the user to listen for voice pacing and chapter music transitions?
