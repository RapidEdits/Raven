---
name: aftereffects-motion
description: Create and revise native After Effects projects with Raven.
---

# After Effects Motion

Use create_motion_graphic for a new composition. Keep type and supported shapes editable on separate, named layers. Plan the positions and transform keys in composition coordinates and keep the key times inside the requested duration.

For a revision, first read_document for the current artifact and version. In an imported AEP, use the composition ID, layer numbers, and key_times from the native inventory. Match a layer by its purpose and saved name before changing it.

Combine related title, caption, duration and timing changes in one edit_motion_graphic call. Keep the artifact ID and current base version. Use title for the composition name and text_edits for displayed text. For each timed layer supply one new time per existing supported key, in order. Shift the relevant beats together and check that the latest one fits.

For native easing on imported projects, use easing_edits on a selected transform property. Give the adjacent key times after retiming and choose each handle's influence to suit the intended entrance or settle. Raven applies and checks the Bezier handles in After Effects. Preserve the rest of the layer's animation.

Keep unrelated layers, interpolation, and linked media in the native project. Resolve a stale version by rereading the artifact. For a missing file, uneditable property, or unavailable composition, relay the tool result and use the next supported action that fits the request. Confirm the new version only after Raven has saved the project and render.
