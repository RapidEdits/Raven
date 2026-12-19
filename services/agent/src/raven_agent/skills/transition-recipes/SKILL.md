---
name: transition-recipes
description: Choose and verify editable picture and audio joins from what adjoining shots share.
---

# Choose the join

Read the brief and sample the footage widely. Review the promising selects again around the action, speech and reaction. Record the source range, visible event, audio cue and uncertainty. Cut for clarity and emotion first, then check rhythm, eye trace, screen direction and geography. Compare a plain cut at normal speed before adding an effect.

- **Vlog** Build around a person making a choice or discovering something. Give the reaction time to land. A J-cut can introduce a new location before the image changes.
- **Gameplay story** Keep objective, teamwork or mistake, reversal and reaction in order. Keep HUD and teammate audio readable. Use a dip when a genuine chapter ends.
- **Narrative** Start with spatial and emotional continuity. Cut on action or hold on a reaction. Dissolve only when both shots can share the image without a distracting ghost.
- **Montage** Use subsecond selects when the action remains readable. Mark impacts and compare them with the music phrase or rising tension. Save the most visible treatment for the peak.
- **Mixed** Compress repeated attempts, then return to normal pacing for the decisive play. Cue a cold open, replay or large time shift clearly.

# Available through desktop assembly

Times below assume 30 fps. C is the planned picture boundary. The user can change native layer bounds, levels and keyframes in the AEP. Raven reduces timing to fit the neighboring shots and records unavailable handles and the replacement.

| Recipe | Use, example and failure | Handles and native controls |
|---|---|---|
| Clean cut | Match an entering hand or cut from a player’s look to the threat. A reverse angle can break screen direction. Try a cutaway if it does. | Zero overlap. Adjust the trims and placement. |
| Cross dissolve | Bridge different moments of the same quiet room. Fast bodies can produce a distracting double image. Use a dip or a clean cut if needed. | Start with 6–12 total frames. Extend A past C and B before C. Put B above A and key its Opacity from 0 to 100, with A opaque. Start linear. Needs half the overlap on each source. |
| Dip to black | Use a short breath after a scare or before a new chapter. A dip inside a decisive action hides the action. | Start with 4–6 frames per side. No extra source handles. Key A down to 0 by C−1 and B from 0 at C over black. |
| Eased zoom | Carry the viewer’s eye from a doorway to the next shot’s central subject. It can obscure UI at the edges. | Start with 4–7 frames per side. No extra handles. Use Scale and center framing. Push to about 118% on A and settle from the same framing on B. Ease the outer keys and keep the seam moving. |
| Eased rotation | Continue an existing camera roll into a compatible angle. A static horizon exposes the trick. | Start with 4–7 frames per side. No extra handles. Rotate A toward 8° and B from −8° toward neutral. Compensate Scale for corners. Ease the outer keys and inspect the seam and edges. |
| Whip | Carry a rightward turn into a new corridor. A different motion direction reads as a jump. | Start with 4–7 frames per side. No extra handles. Key Position in the same perceived direction through C and overscan with Scale. Inspect exposed edges, focus and motion at normal speed. A cut on motion is the fallback. |
| J-cut or L-cut | Hear a sound before revealing it, or hold a speaker’s audio under a reaction. Reject competing dialogue that harms intelligibility. | Start with 5–15 frames. Split picture and audio into editable layers. J needs B preroll; L needs A postroll. Move just the audio boundary, retain source sync, and key both Audio Levels with a center near −3 dB. Use a clean cut if the audio or handles are unavailable. |

# Guidance for manual work

These are native-editor techniques to practice and verify before adding them to the assembly tool. For each, first compare a clean cut. Scale durations to the project frame rate.

| Family | Recipe, suitable footage and example | Native controls, timing, failure and fallback |
|---|---|---|
| Editorial | Cut on action, match-on-action, graphic, color, movement or eyeline match. Use related shape, direction, gaze or color, such as a cup rim to a clock. | Place the boundary at the strongest common position. No extra handles or animated keys. If the comparison reads as coincidence, use a regular cut. |
| Editorial | Jump cut to compress waiting, smash cut for a deliberate tone change, reaction cut, cutaway, insert, cross-cut and intercut. Show a reaction to a joke or intercut converging goals. | Trim and alternate discrete shots, preserving spatial cues and when events occur. No overlap needed. Drop distracting inserts or return to chronological coverage when the timing becomes ambiguous. |
| Fades | Fade in/out, dip to white or color, blur dissolve and luma dissolve. Use a short tonal change to signal a passage between related scenes. | Animate Opacity against an editable solid, or animate blur/threshold over a 6–16 frame overlap with handles on both sources. Avoid muddy double images or flashes. Fall back to a dip to black. |
| Audio | Ambience bridge, sound match, audio crossfade, music phrase cut or cut to silence. Carry room tone between setups, or use a musical phrase boundary before a reveal. | Separate audio layers, key Audio Levels across 5–20 frames for short joins, check at normal speed. Need only the intended overlap on the audio sources. Preserve words and sync. Use a straight picture cut with clean source audio if the bridge conflicts. |
| Position | Slide, push, whip tilt, diagonal whip, shake-to-cut or snap reframe. Continue appropriate movement, such as following a character behind a pillar. | Animate Position and overscan Scale around C over 6–16 frames. Apply editable Directional Blur if required. Handles optional unless also overlapping. Inspect all edges and abandon the effect if movement no longer reads. |
| Scale and rotation | Pull-out, snap zoom, object zoom, radial blur, clockwise/counterclockwise spin, roll or zoom plus rotation. Use a shared focal point. | Set Anchor Point and Position, then key Scale and Rotation over 6–18 frames. Overscan throughout. Handles optional for hard joins. Keep a plain reframe if details are obscured. |
| Geometric wipes | Linear, diagonal, split, iris in/out, radial, clock, shape or grid. Reveal the next shot along an existing line or recurring graphic. | Overlap 8–20 frames with handles. Animate an editable mask path, wipe completion or matte and control feather. A decorative direction that fights movement calls for a straight cut. |
| Tracked reveals | Foreground wipe, hand/lens cover, wall pass, doorway, screen replacement, sky/ground match or masked subject reveal. Use a well-defined occluding edge. | Track or keyframe Mask Path/Position and Feather. Cover the seam during 4–16 frames of overlap when needed. Check slipping edges and occlusion. Cut at maximum cover if tracking fails. |
| Light and texture | Defocus/refocus, directional blur, flash, light leak, flare, film burn, exposure ramp or grain/texture reveal. Match a lens flare or anticipated light change. | Key Blur, Exposure or texture Opacity from neutral and back over 4–16 frames. Handles required when layering two shot tails. Use licensed elements and avoid repeated flashes. Prefer a soft dip if details disappear. |
| Time and rhythm | Speed ramp, freeze-frame handoff, stutter, time-lapse, slow exit or beat-synced cut. Mark an impact before adjusting time. | Key Time Remapping with an explicit source-to-output map, or hold frames. In Raven, give the shot speed ranges (source frames and rate); Raven writes linear Time Remap keys and counts the output frames. Retimed shots cannot use handle transitions (dissolve, J/L cut); Raven falls back to a dip or cut. For beat sync, Raven moves only unlocked, unretimed outgoing shot ends to the nearest detected beat within tolerance. Check interpolation artifacts, lip sync and audio. Use an unretimed cut if an impact drifts. |
| Impact finishing | Camera shake, white flash, beat pulse, elastic text pop and motion blur on a hit or a musical accent. Land each one on the impact frame, not before it. | Drive it with expressions that read sliders on one controls null, so one change retunes the edit. In Raven, give the shot impacts (source frame, shake px, frames, flash), set beat_pulse with a music bed, overlay style pop and motion_blur. Raven writes a decaying sine shake with overscale cover, a beat envelope from the detected grid, a flash fade and an elastic scale, then checks each expression's value at a known frame after reopening. Keep it rare: two or three hits a minute. |
| Graphics | RGB split, glitch, pixelation, displacement, ripple, lens warp, split screen, collage, frame zoom, 3D flip or parallax. Use a screen, device or intentional chapter boundary. | Animate editable effect values, masks, precomp transforms or 3D position through an 8–20 frame window. Source handles only for actual overlap. Check small text and edges. Fall back to a clean cut or simple shape wipe. |

# References and practice

- Adobe, *Control speed between keyframes*, sections on temporal interpolation and Speed/Value Graph. Check the zoom and rotation outer keys in the native synthetic montage. https://helpx.adobe.com/after-effects/desktop/animate-in-after-effects/speed-between-keyframes/speed.html
- Adobe Learn, *Create dynamic movement between keyframes with the Graph Editor*. Compare the linear dissolve with eased scale at the seam and watch at normal speed. https://www.adobe.com/learn/after-effects/web/adjusting-keyframes-dynamic-movement
- StudioBinder, *Types of Editing Transitions in Film* and *Walter Murch’s Rule of Six*. Try a regular cut before choosing a dissolve or J-cut, and prioritize the reaction that changes the story. The guidance applies to the synthetic creator, gameplay and narrative fixtures. https://www.studiobinder.com/blog/types-of-editing-transitions-in-film/ https://www.studiobinder.com/blog/walter-murch-rule-of-six/
- Adobe Premiere, *Create video transitions using clip handles*. Confirm what exists outside the trim. Try a join with missing handles and record the chosen fallback. https://helpx.adobe.com/premiere/desktop/add-video-effects/apply-video-transitions/video-transitions-using-clip-handles.html
- Blackmagic Design, *DaVinci Resolve Training*, Editor’s Guide and Fairlight training. Use the written lessons on trimming, story and dialogue balancing when a referenced creator video cannot be reviewed. https://www.blackmagicdesign.com/products/davinciresolve/training
- Film Editing Pro, *The Subtle Craft of Music Editing*. Find phrase boundaries and place accents selectively. No music change is implied by adding a transition. https://www.filmeditingpro.com/edit-tip-the-subtle-craft-of-music-editing/
- YouTube Help, *Key moments for audience retention*. Use authorized audience analytics only. Relate intro exits, dips and spikes to actual changes in the timeline and test a revision. https://support.google.com/youtube/answer/9314415?hl=en

Before delivery reopen the AEP, check the timing and keys, and play the opening, the important joins, the fastest passage and the ending. Look for blank frames, exposed edges, obscured HUD, incorrect audio overlap and inaccurate runtime. Explain any fallback in the edit log.
