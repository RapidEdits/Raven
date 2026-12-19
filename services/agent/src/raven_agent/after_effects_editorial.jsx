var ravenEditorial = (function () {
    // ExtendScript mis-evaluates chained ternaries, so overlay placement uses a lookup table.
    var PLACES = {top: .14, center: .5, bottom: .86};
    var properties = {opacity: "ADBE Opacity", scale: "ADBE Scale",
                      rotation: "ADBE Rotate Z", position: "ADBE Position"};

    function property(layer, name) {
        if (name === "audio") return layer.property("ADBE Audio Group").property("ADBE Audio Levels");
        return layer.property("ADBE Transform Group").property(properties[name]);
    }

    function value(name, v) {
        return name === "scale" ? [v, v] : v;
    }

    function applyKeys(layer, tracks, fps, audio) {
        for (var name in tracks) {
            if ((name === "audio") !== audio) continue;
            var p = property(layer, name);
            var keys = tracks[name];
            for (var i = 0; i < keys.length; i++) {
                p.setValueAtTime(keys[i].frame / fps, value(name, keys[i].value));
            }
            for (var j = 0; j < keys.length; j++) {
                var key = keys[j];
                var index = p.nearestKeyIndex(key.frame / fps);
                p.setInterpolationTypeAtKey(index, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
                if (key["in"]) ravenEaseHandle(p, index, true, key["in"]);
                if (key.out) ravenEaseHandle(p, index, false, key.out);
            }
        }
    }

    function applyRemap(layer, shot, fps) {
        // Native speed ramp: linear Time Remap keys from output frame to source frame.
        layer.startTime = 0;
        layer.timeRemapEnabled = true;
        var remap = layer.property("ADBE Time Remapping");
        layer.outPoint = shot.remap[shot.remap.length - 1][0] / fps;
        for (var i = 0; i < shot.remap.length; i++) {
            remap.setValueAtTime(shot.remap[i][0] / fps, shot.remap[i][1] / fps);
        }
        for (var k = remap.numKeys; k >= 1; k--) {
            var keep = false;
            for (var j = 0; j < shot.remap.length; j++) {
                if (Math.abs(remap.keyTime(k) * fps - shot.remap[j][0]) < .01) keep = true;
            }
            if (!keep) remap.removeKey(k);
        }
        for (var n = 1; n <= remap.numKeys; n++) {
            remap.setInterpolationTypeAtKey(n, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
        }
    }

    function applyExpressions(layer, expressions) {
        // Raven writes these from named treatments; the model never supplies expression code.
        for (var name in expressions) {
            var p = property(layer, name);
            p.expression = expressions[name];
            p.expressionEnabled = true;
        }
    }

    // Grade effects by match name. Levels (Individual Controls) values are 0-1: RGB input black 0004, white 0005,
    // gamma 0006. Basic Levels and Hue/Saturation lost scripted values on save in AE 2020, so saturation uses Vibrance.
    function gradeSpec(shot, look) {
        // Effect name -> [match name, [[parameter, value], ...]] so build and verify share one table.
        var spec = [];
        if (shot && shot.correct) {
            var c = shot.correct;
            spec.push(["Balance levels", "ADBE Pro Levels2", [["0004", c.black], ["0005", c.white], ["0006", c.gamma]]]);
            if (c.saturation) spec.push(["Balance saturation", "ADBE Vibrance", [["0002", c.saturation]]]);
        }
        if (look) {
            if (look.contrast) spec.push(["Look contrast", "ADBE Brightness & Contrast 2", [["0002", look.contrast], ["0003", 0]]]);
            if (look.saturation) spec.push(["Look saturation", "ADBE Vibrance", [["0001", look.saturation / 2], ["0002", look.saturation]]]);
            if (look.warmth) {
                // Levels (Individual Controls): red gamma 0013 up and blue gamma 0027 down warms the image.
                spec.push(["Look warmth", "ADBE Pro Levels2", [["0013", 1 + .15 * look.warmth], ["0027", 1 - .15 * look.warmth]]]);
            }
        }
        return spec;
    }

    function applyGrade(layer, spec) {
        for (var i = 0; i < spec.length; i++) {
            var fx = layer.property("ADBE Effect Parade").addProperty(spec[i][1]);
            fx.name = spec[i][0];
            for (var j = 0; j < spec[i][2].length; j++) {
                fx.property(spec[i][1] + "-" + spec[i][2][j][0]).setValue(spec[i][2][j][1]);
            }
        }
    }

    function checkGrade(layer, spec) {
        for (var i = 0; i < spec.length; i++) {
            var fx = layer.property("ADBE Effect Parade").property(spec[i][0]);
            if (!fx || fx.matchName !== spec[i][1]) throw new Error("Grade effect " + spec[i][0] + " is missing on " + layer.name);
            for (var j = 0; j < spec[i][2].length; j++) {
                try {
                    near(fx.property(spec[i][1] + "-" + spec[i][2][j][0]).value, spec[i][2][j][1]);
                } catch (e) {
                    throw new Error(spec[i][0] + " parameter " + spec[i][2][j][0] + " on " + layer.name + ": " + e.message);
                }
            }
        }
    }

    function addVignette(comp, scene) {
        var w = scene.width, h = scene.height, cx = w / 2, cy = h / 2, rx = w * .62, ry = h * .68, k = .5523;
        var layer = comp.layers.addSolid([0, 0, 0], "Look vignette", w, h, 1, comp.duration);
        var mask = layer.property("ADBE Mask Parade").addProperty("ADBE Mask Atom");
        var shape = new Shape();
        shape.vertices = [[cx, cy - ry], [cx + rx, cy], [cx, cy + ry], [cx - rx, cy]];
        shape.inTangents = [[-k * rx, 0], [0, -k * ry], [k * rx, 0], [0, k * ry]];
        shape.outTangents = [[k * rx, 0], [0, k * ry], [-k * rx, 0], [0, -k * ry]];
        shape.closed = true;
        mask.property("ADBE Mask Shape").setValue(shape);
        mask.inverted = true;
        mask.property("ADBE Mask Feather").setValue([w * .3, w * .3]);
        property(layer, "opacity").setValue(scene.look.vignette);
    }

    function addControls(comp, controls) {
        if (!controls || !controls.length) return;
        var ctl = comp.layers.addNull(comp.duration);
        ctl.name = "Edit controls";
        for (var i = 0; i < controls.length; i++) {
            var slider = ctl.property("ADBE Effect Parade").addProperty("ADBE Slider Control");
            slider.name = controls[i].name;
            slider.property(1).setValue(controls[i].value);
        }
    }

    function makeLayer(comp, media, shot, scene, index, audio) {
        var layer = comp.layers.add(media);
        var kind = audio ? "audio" : "picture";
        layer.name = kind + " " + index + " " + shot.clip;
        if (shot.remap) {
            applyRemap(layer, shot, scene.fps);
        } else {
            layer.stretch = shot.stretch * 100;
            layer.startTime = (shot["in"] - shot.source_start * shot.stretch) / scene.fps;
        }
        layer.inPoint = shot[kind + "_in"] / scene.fps;
        layer.outPoint = shot[kind + "_out"] / scene.fps;
        layer.enabled = !audio;
        layer.audioEnabled = audio;
        if (!audio) {
            property(layer, "scale").setValue([shot.scale, shot.scale]);
            property(layer, "position").setValue([scene.width / 2, scene.height / 2]);
        } else if (!layer.hasAudio) {
            throw new Error("A selected source audio stream did not import.");
        }
        if (audio && shot.audio_db && !shot.keys.audio) {
            property(layer, "audio").setValue([shot.audio_db, shot.audio_db]);
        }
        applyKeys(layer, shot.keys, scene.fps, audio);
        if (!audio) {
            applyGrade(layer, gradeSpec(shot, null));
            if (shot.expressions) applyExpressions(layer, shot.expressions);
            layer.motionBlur = !!shot.motion_blur;
        }
    }

    function build(project, scene, addText) {
        var comp = project.items.addComp(scene.title, scene.width, scene.height, 1, scene.seconds, scene.fps);
        var sources = {};
        for (var clip in scene.sources) {
            var source = File(scene.sources[clip]);
            if (!source.exists) throw new Error("Registered source " + clip + " is missing.");
            var options = new ImportOptions(source);
            options.sequence = false;
            options.importAs = ImportAsType.FOOTAGE;
            sources[clip] = project.importFile(options);
        }
        addControls(comp, scene.controls);
        comp.motionBlur = !!scene.motion_blur;
        for (var i = 0; i < scene.layers.length; i++) {
            var shot = scene.layers[i];
            makeLayer(comp, sources[shot.clip], shot, scene, i + 1, false);
            if (shot.audio) makeLayer(comp, sources[shot.clip], shot, scene, i + 1, true);
        }
        if (scene.music) {
            var music = comp.layers.add(sources[scene.music.clip]);
            music.name = "Music " + scene.music.clip;
            music.startTime = -scene.music.start;
            music.inPoint = 0;
            music.outPoint = scene.music.frames / scene.fps;
            music.enabled = false;
            music.audioEnabled = true;
            if (!music.hasAudio) throw new Error("The music source has no audio stream.");
            property(music, "audio").setValue([scene.music.gain_db, scene.music.gain_db]);
        }
        if (scene.look) {
            var lookSpec = gradeSpec(null, scene.look);
            if (lookSpec.length) {
                var look = comp.layers.addSolid([1, 1, 1], "Look", scene.width, scene.height, 1, comp.duration);
                look.adjustmentLayer = true;
                applyGrade(look, lookSpec);
            }
            if (scene.look.vignette) addVignette(comp, scene);
        }
        var showTitle = scene.title_card === null || scene.title_card === undefined ?
            scene.frames >= scene.fps * 4 : scene.title_card;
        if (showTitle) {
            var title = addText(comp, {text: scene.title_text || scene.title, font_size: Math.round(scene.height * .06),
                                       color: "#FFFFFF", weight: "bold"});
            title.name = "Opening title";
            var tin = Math.min(1, scene.seconds * .1);
            title.inPoint = tin;
            title.outPoint = Math.max(tin + .5, Math.min(tin + 3, scene.seconds - .25));
            var opacity = property(title, "opacity");
            opacity.setValueAtTime(tin, 0);
            opacity.setValueAtTime(tin + .25, 100);
        }
        var overlays = scene.overlays || [];
        for (var o = 0; o < overlays.length; o++) {
            var item = overlays[o];
            var text = addText(comp, {text: item.text, font_size: Math.round(scene.height * .045),
                                      color: "#FFFFFF", weight: "bold"});
            text.name = "Text " + (o + 1);
            property(text, "position").setValue([scene.width / 2, scene.height * PLACES[item.place]]);
            text.inPoint = item.start / scene.fps;
            text.outPoint = item.end / scene.fps;
            var fade = Math.min(6, Math.floor((item.end - item.start) / 3)) / scene.fps;
            var op = property(text, "opacity");
            op.setValueAtTime(item.start / scene.fps, 0);
            op.setValueAtTime(item.start / scene.fps + fade, 100);
            op.setValueAtTime(item.end / scene.fps - fade, 100);
            op.setValueAtTime(item.end / scene.fps, 0);
            if (item.expression) property(text, "scale").expression = item.expression;
        }
        var flashes = scene.flashes || [];
        for (var f = 0; f < flashes.length; f++) {
            var flash = comp.layers.addSolid([1, 1, 1], flashes[f].name, scene.width, scene.height, 1, comp.duration);
            flash.inPoint = flashes[f].frame / scene.fps;
            flash.outPoint = (flashes[f].frame + flashes[f].frames) / scene.fps;
            property(flash, "opacity").expression = flashes[f].expression;
        }
        return comp;
    }

    function near(left, right) {
        if (left instanceof Array) {
            if (!(right instanceof Array) || left.length !== right.length) throw new Error("Vector size changed.");
            for (var i = 0; i < left.length; i++) near(left[i], right[i]);
        } else if (Math.abs(left - right) > .004) {
            throw new Error("Saved native value differs from the editorial plan (" + left + " vs " + right + ").");
        }
    }

    function expressionOn(comp, layerName, name, code) {
        var layer = comp.layer(layerName);
        if (!layer) throw new Error("Expression layer " + layerName + " is missing after reopening.");
        var p = property(layer, name);
        if (!p.expressionEnabled || p.expression !== code) throw new Error("The " + name + " expression on " + layerName + " changed after save.");
        if (p.expressionError) throw new Error("After Effects reports an expression error on " + layerName + ": " + p.expressionError);
        return p;
    }

    function checkExpressions(comp, scene) {
        var controls = scene.controls || [];
        if (controls.length) {
            var ctl = comp.layer("Edit controls");
            if (!ctl) throw new Error("The Edit controls layer is missing after reopening.");
            for (var c = 0; c < controls.length; c++) {
                near(ctl.property("ADBE Effect Parade").property(controls[c].name).property(1).value, controls[c].value);
            }
        }
        near(comp.motionBlur ? 1 : 0, scene.motion_blur ? 1 : 0);
        for (var i = 0; i < scene.layers.length; i++) {
            var shot = scene.layers[i];
            var name = "picture " + (i + 1) + " " + shot.clip;
            for (var prop in (shot.expressions || {})) expressionOn(comp, name, prop, shot.expressions[prop]);
            near(comp.layer(name).motionBlur ? 1 : 0, shot.motion_blur ? 1 : 0);
        }
        var overlays = scene.overlays || [];
        for (var o = 0; o < overlays.length; o++) {
            if (overlays[o].expression) expressionOn(comp, "Text " + (o + 1), "scale", overlays[o].expression);
        }
        var flashes = scene.flashes || [];
        for (var f = 0; f < flashes.length; f++) expressionOn(comp, flashes[f].name, "opacity", flashes[f].expression);
        // Evaluate each expression at a known frame and compare with the value Raven computed beforehand.
        var probes = scene.probes || [];
        for (var n = 0; n < probes.length; n++) {
            var probe = probes[n];
            var p = property(comp.layer(probe.layer), probe.property);
            var t = probe.frame / scene.fps;
            var after = p.valueAtTime(t, false);
            var before = p.valueAtTime(t, true);
            if (probe.offset) {
                near(after[0] - before[0], probe.offset[0]);
                near(after[1] - before[1], probe.offset[1]);
            } else if (probe.ratio) {
                near(after[0] / before[0], probe.ratio);
            } else if (probe.value instanceof Array) {
                for (var v = 0; v < probe.value.length; v++) near(after[v], probe.value[v]);
            } else {
                near(after, probe.value);
            }
        }
    }

    function verify(project, scene) {
        var comp = null;
        for (var item = 1; item <= project.numItems; item++) {
            var candidate = project.item(item);
            if (candidate instanceof CompItem && candidate.name === scene.title) {
                if (comp) throw new Error("More than one matching editorial composition.");
                comp = candidate;
            }
        }
        if (!comp) throw new Error("The editorial composition is missing after reopening.");
        near(comp.frameRate, scene.fps);
        near(comp.width, scene.width);
        near(comp.height, scene.height);
        near(comp.duration * scene.fps, scene.frames);
        for (var i = 0; i < scene.layers.length; i++) {
            var shot = scene.layers[i];
            var types = shot.audio ? ["picture", "audio"] : ["picture"];
            for (var j = 0; j < types.length; j++) {
                var kind = types[j];
                var layer = comp.layer(kind + " " + (i + 1) + " " + shot.clip);
                if (!layer || !layer.source.file || layer.source.footageMissing ||
                    layer.source.file.fsName !== File(scene.sources[shot.clip]).fsName ||
                    layer.audioEnabled !== (kind === "audio") || layer.enabled !== (kind === "picture")) {
                    throw new Error("Native source or channel routing changed after save.");
                }
                if (shot.remap) {
                    var remap = layer.property("ADBE Time Remapping");
                    if (!layer.timeRemapEnabled) throw new Error("A speed ramp lost its Time Remap.");
                    near(remap.numKeys, shot.remap.length);
                    for (var r = 0; r < shot.remap.length; r++) {
                        near(remap.keyTime(r + 1) * scene.fps, shot.remap[r][0]);
                        near(remap.keyValue(r + 1) * scene.fps, shot.remap[r][1]);
                    }
                } else {
                    near(layer.startTime * scene.fps, shot["in"] - shot.source_start * shot.stretch);
                    near(layer.stretch, shot.stretch * 100);
                }
                near(layer.inPoint * scene.fps, shot[kind + "_in"]);
                near(layer.outPoint * scene.fps, shot[kind + "_out"]);
                for (var name in shot.keys) {
                    if ((name === "audio") !== (kind === "audio")) continue;
                    var p = property(layer, name);
                    var keys = shot.keys[name];
                    near(p.numKeys, keys.length);
                    for (var n = 0; n < keys.length; n++) {
                        var key = keys[n];
                        var k = p.nearestKeyIndex(key.frame / scene.fps);
                        near(p.keyTime(k) * scene.fps, key.frame);
                        var actual = p.keyValue(k);
                        var expected = value(name, key.value);
                        if (expected instanceof Array) {
                            if (actual.length < expected.length) throw new Error("Invalid vector for " + name);
                            for (var v = 0; v < expected.length; v++) near(actual[v], expected[v]);
                        } else if (actual instanceof Array) {
                            if (actual.length !== 1) throw new Error("Invalid scalar for " + name);
                            near(actual[0], expected);
                        } else {
                            near(actual, expected);
                        }
                        var linear = KeyframeInterpolationType.LINEAR;
                        var bezier = KeyframeInterpolationType.BEZIER;
                        if (p.keyInInterpolationType(k) !== (key["in"] ? bezier : linear) ||
                            p.keyOutInterpolationType(k) !== (key.out ? bezier : linear)) {
                            throw new Error("Native interpolation changed.");
                        }
                        if (key["in"]) near(p.keyInTemporalEase(k)[0].influence, key["in"]);
                        if (key.out) near(p.keyOutTemporalEase(k)[0].influence, key.out);
                    }
                }
            }
        }
        var overlays = scene.overlays || [];
        for (var o = 0; o < overlays.length; o++) {
            var text = comp.layer("Text " + (o + 1));
            if (!text || text.property("ADBE Text Properties").property("ADBE Text Document").value.text !== overlays[o].text) {
                throw new Error("An editable text overlay changed after save.");
            }
            var at = property(text, "position").value;
            if (Math.abs(at[1] - scene.height * PLACES[overlays[o].place]) > .5) {
                throw new Error("Text overlay position " + at.toString() + " differs from its placement.");
            }
        }
        checkExpressions(comp, scene);
        for (var g = 0; g < scene.layers.length; g++) {
            checkGrade(comp.layer("picture " + (g + 1) + " " + scene.layers[g].clip), gradeSpec(scene.layers[g], null));
        }
        if (scene.look) {
            var lookSpec = gradeSpec(null, scene.look);
            if (lookSpec.length) {
                var look = comp.layer("Look");
                if (!look || !look.adjustmentLayer) throw new Error("The Look adjustment layer changed after save.");
                checkGrade(look, lookSpec);
            }
            if (scene.look.vignette) {
                var vignette = comp.layer("Look vignette");
                if (!vignette || !vignette.property("ADBE Mask Parade").property(1).inverted) throw new Error("The vignette changed after save.");
                near(property(vignette, "opacity").value, scene.look.vignette);
            }
        }
        if (scene.music) {
            var music = comp.layer("Music " + scene.music.clip);
            if (!music || !music.audioEnabled || music.enabled) throw new Error("The music bed changed after save.");
            near(music.startTime, -scene.music.start);
        }
        return comp;
    }

    return {build: build, verify: verify};
}());
