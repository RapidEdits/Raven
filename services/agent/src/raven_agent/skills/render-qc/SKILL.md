---
name: render-qc
description: Review render integrity and the visual beats affected by an edit.
---

# Render QC

Match the output to the requested artifact and version. Inspect the successful render result for composition size, rate and duration. Raven checks the encoded frame count against the intended interval before saving the render.

Use read_document on the saved motion artifact. The project_matches_saved_hash and render_matches_saved_hash results indicate whether the current files agree with the recorded version. A null render result means that version has no stored video. A failed hash check means the file is missing or changed.

For an edit, compare the requested before-and-after beats. Useful review moments are the first visible change, the transition, and the final hold. Compare versions at the same timestamp for a timing edit, and inspect the current MP4 or available frames before drawing conclusions about readability, missing elements or motion continuity.

Report technical checks separately from visual and audio observations. A saved render and a matching hash establish which file was produced. Base visual and audio observations on evidence such as supplied frames, clip playback, or an actual analysis result. Point the user to the saved version in the artifact panel.
