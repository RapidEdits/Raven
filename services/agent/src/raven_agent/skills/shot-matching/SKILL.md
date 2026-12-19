---
name: shot-matching
description: Balance and match footage before applying a look, using the editor's viewer and scopes.
---

1. Check the footage's input color space and intended output in the editor. Treat a tagged SDR capture as SDR unless the source proves otherwise. Avoid applying a log conversion to display-ready footage.
2. Choose a reference shot per lighting setup. Use the waveform to check shadow detail and highlight headroom, and RGB parade to check unintended channel imbalance. Compare the graded and bypassed shot in the viewer.
3. Match neighboring shots within a scene before adding style. Preserve deliberate differences such as night vision, emergency lights and flashes. Adjust only the shots that need it. Avoid lifting every dark shot equally or flattening the shadow separation.
4. Apply the look gently after balance. Check dark movement, bright HUD elements and saturated effects on both sides of each corrected cut. With scopes or picture unavailable, leave grading pending and record the limitation.
5. Verify that the output color space matches the target, then play the local export through and check for unexpected black frames or color shifts.

Original Raven guidance informed by Blackmagic Design's Colorist Guide. See `../NOTICE.md` for the source.
