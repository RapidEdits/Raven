// Raven native multi-section projects. ravenScene.sections is validated data from the Raven service.
var ravenProject = (function () {
    function rgb(hex) {
        return [parseInt(hex.substr(1, 2), 16) / 255, parseInt(hex.substr(3, 2), 16) / 255,
                parseInt(hex.substr(5, 2), 16) / 255];
    }

    function has(v) { return typeof v === "number"; }

    function easeDims(p) {
        var t = p.propertyValueType;
        if (t === PropertyValueType.TwoD || t === PropertyValueType.ThreeD) return p.value.length;
        return 1;
    }

    function setInterp(p, index, ease, influence) {
        var linear = KeyframeInterpolationType.LINEAR, bezier = KeyframeInterpolationType.BEZIER,
            hold = KeyframeInterpolationType.HOLD;
        if (ease === "hold") {
            p.setInterpolationTypeAtKey(index, linear, hold);
            return;
        }
        if (ease === "linear") {
            p.setInterpolationTypeAtKey(index, linear, linear);
            return;
        }
        var dims = easeDims(p);
        var inInf = (ease === "ease" || ease === "ease_in" || ease === "snap") ? influence : 0.1;
        var outInf = (ease === "ease" || ease === "ease_out") ? influence : (ease === "snap" ? 15 : 0.1);
        var inE = [], outE = [];
        for (var d = 0; d < dims; d++) {
            inE.push(new KeyframeEase(0, inInf));
            outE.push(new KeyframeEase(0, outInf));
        }
        p.setInterpolationTypeAtKey(index, bezier, bezier);
        p.setTemporalEaseAtKey(index, inE, outE);
        if (ease === "ease_in") p.setInterpolationTypeAtKey(index, bezier, linear);
        if (ease === "ease_out") p.setInterpolationTypeAtKey(index, linear, bezier);
    }

    // Write a list of {time, value, ease, influence} samples onto a property.
    function keyProperty(p, samples, offset) {
        if (!samples.length) return;
        for (var i = 0; i < samples.length; i++) p.setValueAtTime(samples[i].time + offset, samples[i].value);
        for (var j = 0; j < samples.length; j++) {
            setInterp(p, p.nearestKeyIndex(samples[j].time + offset), samples[j].ease, samples[j].influence);
        }
    }

    function channel(keys, fields, initial) {
        var current = initial.slice(), out = [];
        for (var i = 0; i < keys.length; i++) {
            var k = keys[i], hit = false;
            for (var f = 0; f < fields.length; f++) {
                if (fields[f] && has(k[fields[f]])) {
                    current[f] = k[fields[f]];
                    hit = true;
                }
            }
            if (hit) out.push({time: k.time, value: current.length === 1 ? current[0] : current.slice(),
                               ease: k.ease || "ease", influence: k.influence || 70});
        }
        return out;
    }

    function scaleChannel(keys, initial) {
        var current = initial.slice(), out = [];
        for (var i = 0; i < keys.length; i++) {
            var k = keys[i], hit = false;
            if (has(k.scale)) { current = [k.scale, k.scale]; hit = true; }
            if (has(k.scale_x)) { current[0] = k.scale_x; hit = true; }
            if (has(k.scale_y)) { current[1] = k.scale_y; hit = true; }
            if (hit) out.push({time: k.time, value: current.slice(), ease: k.ease || "ease", influence: k.influence || 70});
        }
        return out;
    }

    function effect(layer, matchName) {
        var parade = layer.property("ADBE Effect Parade");
        for (var i = 1; i <= parade.numProperties; i++) {
            if (parade.property(i).matchName === matchName) return parade.property(i);
        }
        return parade.addProperty(matchName);
    }

    function percentValue(p, v) {
        return (p.hasMax && p.maxValue > 100) ? v * 2.55 : v;
    }

    function addEffects(layer, item) {
        var list = item.effects || [];
        for (var i = 0; i < list.length; i++) {
            var e = list[i];
            if (e.type === "blur") {
                var blur = effect(layer, "ADBE Gaussian Blur 2");
                blur.property("ADBE Gaussian Blur 2-0001").setValue(e.amount);
                blur.property("ADBE Gaussian Blur 2-0003").setValue(1);
            } else if (e.type === "shadow") {
                var s = layer.property("ADBE Effect Parade").addProperty("ADBE Drop Shadow");
                s.property("ADBE Drop Shadow-0001").setValue(rgb(e.color || "#000000"));
                var op = s.property("ADBE Drop Shadow-0002");
                op.setValue(percentValue(op, e.opacity));
                s.property("ADBE Drop Shadow-0003").setValue(e.direction);
                s.property("ADBE Drop Shadow-0004").setValue(e.distance);
                s.property("ADBE Drop Shadow-0005").setValue(e.amount);
            } else if (e.type === "glow") {
                var g = layer.property("ADBE Effect Parade").addProperty("ADBE Glo2");
                g.property("ADBE Glo2-0003").setValue(e.amount);
                g.property("ADBE Glo2-0004").setValue(Math.max(.1, e.opacity / 50));
            } else if (e.type === "fill") {
                var f = layer.property("ADBE Effect Parade").addProperty("ADBE Fill");
                f.property("ADBE Fill-0002").setValue(rgb(e.color || "#FFFFFF"));
            }
        }
    }

    function toLayer(point, position, anchor) {
        return [point[0] - position[0] + anchor[0], point[1] - position[1] + anchor[1]];
    }

    function addGradient(layer, g, position, anchor) {
        var ramp = layer.property("ADBE Effect Parade").addProperty("ADBE Ramp");
        ramp.property("ADBE Ramp-0001").setValue(toLayer(g.start, position, anchor));
        ramp.property("ADBE Ramp-0002").setValue(rgb(g.start_color));
        ramp.property("ADBE Ramp-0003").setValue(toLayer(g.end, position, anchor));
        ramp.property("ADBE Ramp-0004").setValue(rgb(g.end_color));
        ramp.property("ADBE Ramp-0005").setValue(g.kind === "radial" ? 2 : 1);
    }

    function addMasks(layer, item, position, anchor) {
        var masks = item.masks || [];
        for (var i = 0; i < masks.length; i++) {
            var m = masks[i];
            var tl = toLayer([m.box[0], m.box[1]], position, anchor);
            var w = m.box[2], h = m.box[3];
            var shape = new Shape();
            if (m.shape === "ellipse") {
                var cx = tl[0] + w / 2, cy = tl[1] + h / 2, k = 0.5523;
                shape.vertices = [[cx, tl[1]], [tl[0] + w, cy], [cx, tl[1] + h], [tl[0], cy]];
                shape.inTangents = [[-w / 2 * k, 0], [0, -h / 2 * k], [w / 2 * k, 0], [0, h / 2 * k]];
                shape.outTangents = [[w / 2 * k, 0], [0, h / 2 * k], [-w / 2 * k, 0], [0, -h / 2 * k]];
            } else {
                shape.vertices = [[tl[0], tl[1]], [tl[0] + w, tl[1]], [tl[0] + w, tl[1] + h], [tl[0], tl[1] + h]];
            }
            shape.closed = true;
            var atom = layer.property("ADBE Mask Parade").addProperty("ADBE Mask Atom");
            atom.property("ADBE Mask Shape").setValue(shape);
            atom.property("ADBE Mask Feather").setValue([m.feather, m.feather]);
            atom.inverted = !!m.inverted;
            atom.name = "Mask " + (i + 1);
        }
    }

    function textLayer(comp, item) {
        var layer = comp.layers.addText(item.text.replace(/\n/g, "\r"));
        var source = layer.property("ADBE Text Properties").property("ADBE Text Document");
        var doc = source.value;
        doc.font = item.font_name;
        doc.fontSize = item.font_size;
        doc.applyFill = true;
        doc.fillColor = rgb(item.color || "#000000");
        doc.applyStroke = false;
        doc.tracking = item.tracking || 0;
        if (has(item.leading)) {
            doc.autoLeading = false;
            doc.leading = item.leading;
        }
        doc.justification = item.justify === "left" ? ParagraphJustification.LEFT_JUSTIFY :
            item.justify === "right" ? ParagraphJustification.RIGHT_JUSTIFY : ParagraphJustification.CENTER_JUSTIFY;
        source.setValue(doc);
        var r = layer.sourceRectAtTime(0, false);
        // ExtendScript mis-evaluates chained ternaries; use explicit branches.
        var ax = r.left + r.width / 2;
        if (item.justify === "left") ax = r.left;
        if (item.justify === "right") ax = r.left + r.width;
        return {layer: layer, anchor: [ax, r.top + r.height / 2]};
    }

    function shapeLayer(comp, item) {
        var layer = comp.layers.addShape();
        var group = layer.property("ADBE Root Vectors Group").addProperty("ADBE Vector Group");
        group.name = item.kind;
        var contents = group.property("ADBE Vectors Group");
        var geom;
        if (item.kind === "rectangle") {
            geom = contents.addProperty("ADBE Vector Shape - Rect");
            geom.property("ADBE Vector Rect Size").setValue(item.size);
            geom.property("ADBE Vector Rect Roundness").setValue(item.roundness || 0);
        } else if (item.kind === "ellipse") {
            geom = contents.addProperty("ADBE Vector Shape - Ellipse");
            geom.property("ADBE Vector Ellipse Size").setValue(item.size);
        } else {
            geom = contents.addProperty("ADBE Vector Shape - Group");
            var shape = new Shape();
            shape.vertices = item.points;
            shape.closed = item.closed !== false;
            geom.property("ADBE Vector Shape").setValue(shape);
        }
        if (item.stroke) {
            var stroke = contents.addProperty("ADBE Vector Graphic - Stroke");
            stroke.property("ADBE Vector Stroke Color").setValue(rgb(item.stroke.color));
            stroke.property("ADBE Vector Stroke Width").setValue(item.stroke.width);
            stroke.property("ADBE Vector Stroke Line Cap").setValue(2);
        }
        if (item.color || item.gradient) {
            var fill = contents.addProperty("ADBE Vector Graphic - Fill");
            fill.property("ADBE Vector Fill Color").setValue(rgb(item.color || "#FFFFFF"));
        }
        if (item.stroke && (has(item.trim_start) || hasKey(item, "trim_end"))) {
            var trim = contents.addProperty("ADBE Vector Filter - Trim");
            trim.property("ADBE Vector Trim Start").setValue(item.trim_start || 0);
        }
        return {layer: layer, anchor: [0, 0], geometry: geom};
    }

    function hasKey(item, field) {
        var keys = item.keys || [];
        for (var i = 0; i < keys.length; i++) if (has(keys[i][field])) return true;
        return false;
    }

    function shapeProp(layer, matchName) {
        var group = layer.property("ADBE Root Vectors Group").property(1).property("ADBE Vectors Group");
        for (var i = 1; i <= group.numProperties; i++) {
            var p = group.property(i);
            if (p.matchName === "ADBE Vector Shape - Rect" || p.matchName === "ADBE Vector Shape - Ellipse" ||
                p.matchName === "ADBE Vector Filter - Trim") {
                var child = p.property(matchName);
                if (child) return child;
            }
        }
        return null;
    }

    function animateLayer(layer, item, position, defaults) {
        var keys = item.keys || [];
        var t = layer.property("ADBE Transform Group");
        keyProperty(t.property("ADBE Position"), channel(keys, ["x", "y"], position), 0);
        keyProperty(t.property("ADBE Scale"), scaleChannel(keys, [defaults.scale, defaults.scale]), 0);
        keyProperty(t.property("ADBE Opacity"), channel(keys, ["opacity"], [defaults.opacity]), 0);
        keyProperty(t.property("ADBE Rotate Z"), channel(keys, ["rotation"], [defaults.rotation]), 0);
        if (item.kind === "rectangle" || item.kind === "ellipse") {
            var sizeName = item.kind === "rectangle" ? "ADBE Vector Rect Size" : "ADBE Vector Ellipse Size";
            var size = shapeProp(layer, sizeName);
            if (size) keyProperty(size, channel(keys, ["width", "height"], item.size), 0);
            var round = item.kind === "rectangle" ? shapeProp(layer, "ADBE Vector Rect Roundness") : null;
            if (round) keyProperty(round, channel(keys, ["roundness"], [item.roundness || 0]), 0);
        }
        if (hasKey(item, "trim_end")) {
            var end = shapeProp(layer, "ADBE Vector Trim End");
            if (end) keyProperty(end, channel(keys, ["trim_end"], [100]), 0);
        }
        if (hasKey(item, "blur")) {
            var blur = effect(layer, "ADBE Gaussian Blur 2");
            blur.property("ADBE Gaussian Blur 2-0003").setValue(1);
            keyProperty(blur.property("ADBE Gaussian Blur 2-0001"), channel(keys, ["blur"], [0]), 0);
        }
    }

    function addAnimator(layer, a, index) {
        var group = layer.property("ADBE Text Properties").property("ADBE Text Animators");
        var units = {characters: 1, words: 3, lines: 4}[a.based_on] || 1;
        var width = a.mode === "typewriter" ? 0 : (units === 1 ? 35 : 60);
        function build(name, shape, from, to, t0, t1) {
            var anim = group.addProperty("ADBE Text Animator");
            anim.name = name;
            var props = anim.property("ADBE Text Animator Properties");
            props.addProperty("ADBE Text Opacity").setValue(a.opacity);
            if (a.x_offset || a.y_offset) props.addProperty("ADBE Text Position 3D").setValue([a.x_offset, a.y_offset, 0]);
            if (has(a.scale)) props.addProperty("ADBE Text Scale 3D").setValue([a.scale, a.scale, 100]);
            if (a.blur) props.addProperty("ADBE Text Blur").setValue([a.blur, a.blur]);
            var sel = anim.property("ADBE Text Selectors").addProperty("ADBE Text Selector");
            var adv = sel.property("ADBE Text Range Advanced");
            adv.property("ADBE Text Range Type2").setValue(units);
            adv.property("ADBE Text Range Shape").setValue(shape);
            sel.property("ADBE Text Percent Start").setValue(a.mode === "typewriter" ? 0 : 0);
            sel.property("ADBE Text Percent End").setValue(a.mode === "typewriter" ? 100 : width);
            var offset = sel.property("ADBE Text Percent Offset");
            var ease = a.mode === "typewriter" ? "linear" : "ease";
            keyProperty(offset, [{time: t0, value: from, ease: ease, influence: 60},
                                 {time: t1, value: to, ease: ease, influence: 60}], 0);
        }
        if (a.mode === "typewriter") {
            build("Raven typewriter " + index, 1, 0, 100, a.start, a.end);
        } else {
            build("Raven reveal " + index, 2, -width, 100, a.start, a.end);
        }
        if (has(a.out_start)) {
            build("Raven exit " + index, a.mode === "typewriter" ? 1 : 3,
                  a.mode === "typewriter" ? 100 : -width, a.mode === "typewriter" ? 0 : 100, a.out_start, a.out_end);
        }
    }

    var expressionTargets = {position: "ADBE Position", scale: "ADBE Scale", rotation: "ADBE Rotate Z", opacity: "ADBE Opacity"};
    var blends = {add: BlendingMode.ADD, screen: BlendingMode.SCREEN, multiply: BlendingMode.MULTIPLY,
                  overlay: BlendingMode.OVERLAY, normal: BlendingMode.NORMAL};
    var mattes = {alpha: TrackMatteType.ALPHA, alpha_inverted: TrackMatteType.ALPHA_INVERTED,
                  luma: TrackMatteType.LUMA, luma_inverted: TrackMatteType.LUMA_INVERTED};

    function buildSection(project, scene, section, comps, folder) {
        var comp = project.items.addComp(section.name, scene.width, scene.height, 1, section.seconds, scene.fps);
        comp.parentFolder = folder;
        comp.comment = section.note || "";
        if (section.background) {
            var bg = comp.layers.addSolid(rgb(section.background), "Background", scene.width, scene.height, 1, section.seconds);
            bg.locked = false;
        }
        var made = {};
        var center = [scene.width / 2, scene.height / 2];
        for (var i = 0; i < section.layers.length; i++) {
            var item = section.layers[i];
            var position = item.position ? item.position.slice() : center.slice();
            var created, layer, anchor;
            if (item.kind === "text") {
                created = textLayer(comp, item);
            } else if (item.kind === "solid") {
                var solid = comp.layers.addSolid(rgb(item.color || "#FFFFFF"), item.name, Math.max(1, Math.round(item.size[0])),
                                                 Math.max(1, Math.round(item.size[1])), 1, section.seconds);
                created = {layer: solid, anchor: [solid.width / 2, solid.height / 2]};
            } else if (item.kind === "precomp") {
                var nested = comp.layers.add(comps[item.section]);
                created = {layer: nested, anchor: [scene.width / 2, scene.height / 2]};
            } else if (item.kind === "null") {
                var nl = comp.layers.addNull(section.seconds);
                created = {layer: nl, anchor: [50, 50]};
            } else {
                created = shapeLayer(comp, item);
            }
            layer = created.layer;
            anchor = item.anchor ? item.anchor.slice() : created.anchor;
            layer.name = item.name;
            if (item.note) layer.comment = item.note;
            var tr = layer.property("ADBE Transform Group");
            tr.property("ADBE Anchor Point").setValue(anchor);
            tr.property("ADBE Position").setValue(position);
            tr.property("ADBE Scale").setValue([item.scale, item.scale]);
            tr.property("ADBE Rotate Z").setValue(item.rotation);
            tr.property("ADBE Opacity").setValue(item.opacity);
            if (item.kind === "precomp") layer.startTime = item.start;
            var end = has(item.end) ? item.end : section.seconds;
            layer.inPoint = item.start;
            layer.outPoint = end;
            if (item.blend && item.blend !== "normal") layer.blendingMode = blends[item.blend];
            addMasks(layer, item, position, anchor);
            if (item.gradient && item.kind === "solid") addGradient(layer, item.gradient, position, anchor);
            addEffects(layer, item);
            animateLayer(layer, item, position, {scale: item.scale, opacity: item.opacity, rotation: item.rotation});
            var anims = item.animators || [];
            for (var a = 0; a < anims.length; a++) addAnimator(layer, anims[a], a + 1);
            var exprs = item.expressions || [];
            for (var x = 0; x < exprs.length; x++) {
                tr.property(expressionTargets[exprs[x].property]).expression = exprs[x].code;
            }
            if (item.gradient && item.kind !== "solid") {
                // Shape gradients: a gradient solid matted by the shape and parented to it, so both stay editable.
                var w = item.size ? item.size[0] : 0, h = item.size ? item.size[1] : 0;
                if (item.points) {
                    for (var pi = 0; pi < item.points.length; pi++) {
                        w = Math.max(w, Math.abs(item.points[pi][0]) * 2);
                        h = Math.max(h, Math.abs(item.points[pi][1]) * 2);
                    }
                }
                var fillLayer = comp.layers.addSolid([1, 1, 1], item.name + " gradient", Math.max(4, Math.round(w + 8)),
                                                     Math.max(4, Math.round(h + 8)), 1, section.seconds);
                var fa = [fillLayer.width / 2, fillLayer.height / 2];
                fillLayer.property("ADBE Transform Group").property("ADBE Position").setValue(position);
                addGradient(fillLayer, item.gradient, position, fa);
                fillLayer.inPoint = item.start;
                fillLayer.outPoint = end;
                fillLayer.moveAfter(layer);
                fillLayer.parent = layer;
                fillLayer.trackMatteType = TrackMatteType.ALPHA;
                fillLayer.comment = "Gradient fill for " + item.name + "; edit the Gradient Ramp colors.";
                made[item.name + " gradient"] = fillLayer;
            }
            made[item.name] = layer;
        }
        for (var j = 0; j < section.layers.length; j++) {
            var it = section.layers[j];
            if (it.parent) made[it.name].parent = made[it.parent];
        }
        for (var m = 0; m < section.layers.length; m++) {
            var mt = section.layers[m];
            if (mt.matte) {
                var target = made[mt.name];
                var matteLayer = made[section.layers[m + 1].name];
                if (target.index !== matteLayer.index + 1) target.moveAfter(matteLayer);
                target.trackMatteType = mattes[mt.matte];
            }
        }
        return comp;
    }

    function order(sections) {
        // Nested sections must exist before the sections that use them.
        var done = {}, out = [], byName = {};
        for (var i = 0; i < sections.length; i++) byName[sections[i].name] = sections[i];
        function visit(s) {
            if (done[s.name]) return;
            for (var l = 0; l < s.layers.length; l++) if (s.layers[l].section) visit(byName[s.layers[l].section]);
            done[s.name] = true;
            out.push(s);
        }
        for (var j = 0; j < sections.length; j++) visit(sections[j]);
        return out;
    }

    function build(project, scene) {
        var folder = project.items.addFolder("Raven sections");
        var comps = {};
        var ordered = order(scene.sections);
        for (var i = 0; i < ordered.length; i++) {
            comps[ordered[i].name] = buildSection(project, scene, ordered[i], comps, folder);
        }
        var master = project.items.addComp(scene.title, scene.width, scene.height, 1, scene.seconds, scene.fps);
        var bg = master.layers.addSolid(rgb(scene.background), "Background", scene.width, scene.height, 1, scene.seconds);
        if (scene.guide) {
            var options = new ImportOptions(File(scene.guide));
            options.importAs = ImportAsType.FOOTAGE;
            var footage = project.importFile(options);
            var guide = master.layers.add(footage);
            guide.name = "GUIDE reference picture (hidden, not rendered)";
            guide.guideLayer = true;
            guide.enabled = false;
            guide.audioEnabled = false;
            guide.shy = true;
            guide.comment = "Reference picture for side-by-side checks only. Enable to compare; guide layers do not render.";
            guide.moveAfter(bg);
            if (scene.guide_audio) {
                if (!footage.hasAudio) throw new Error("The reference has no audio stream.");
                var audio = master.layers.add(footage);
                audio.name = "Reference soundtrack (linked audio)";
                audio.enabled = false;
                audio.audioEnabled = true;
            }
        }
        var placed = [];
        for (var s = 0; s < scene.sections.length; s++) if (scene.sections[s].master) placed.push(scene.sections[s]);
        placed.sort(function (a, b) { return a.start - b.start; });
        for (var p = 0; p < placed.length; p++) {
            var sec = placed[p];
            var layer = master.layers.add(comps[sec.name]);
            layer.startTime = sec.start;
            layer.inPoint = sec.start;
            layer.outPoint = Math.min(scene.seconds, sec.start + sec.seconds);
            var tr = layer.property("ADBE Transform Group");
            var keys = sec.keys || [];
            keyProperty(tr.property("ADBE Position"), channel(keys, ["x", "y"], [scene.width / 2, scene.height / 2]), sec.start);
            keyProperty(tr.property("ADBE Scale"), scaleChannel(keys, [100, 100]), sec.start);
            keyProperty(tr.property("ADBE Opacity"), channel(keys, ["opacity"], [100]), sec.start);
            keyProperty(tr.property("ADBE Rotate Z"), channel(keys, ["rotation"], [0]), sec.start);
            if (hasKey(sec, "blur")) {
                var blur = effect(layer, "ADBE Gaussian Blur 2");
                keyProperty(blur.property("ADBE Gaussian Blur 2-0001"), channel(keys, ["blur"], [0]), sec.start);
            }
            layer.comment = sec.note || "";
        }
        master.comment = "Built by Raven from staged native sections.";
        return master;
    }

    function find(project, name) {
        var found = null;
        for (var i = 1; i <= project.numItems; i++) {
            var item = project.item(i);
            if (item instanceof CompItem && item.name === name) {
                if (found) throw new Error("Duplicate composition " + name);
                found = item;
            }
        }
        if (!found) throw new Error("Composition " + name + " is missing after reopening.");
        return found;
    }

    function verify(project, scene) {
        var master = find(project, scene.title);
        if (Math.abs(master.duration * scene.fps - Math.round(scene.seconds * scene.fps)) > .01 ||
            master.frameRate !== scene.fps || master.width !== scene.width) {
            throw new Error("Master composition settings changed.");
        }
        for (var s = 0; s < scene.sections.length; s++) {
            var sec = scene.sections[s];
            var comp = find(project, sec.name);
            var expected = sec.layers.length + (sec.background ? 1 : 0);
            for (var g = 0; g < sec.layers.length; g++) if (sec.layers[g].gradient && sec.layers[g].kind !== "solid") expected++;
            if (comp.numLayers !== expected) throw new Error("Section " + sec.name + " layer count changed.");
            for (var l = 0; l < sec.layers.length; l++) {
                var item = sec.layers[l];
                var layer = comp.layer(item.name);
                if (!layer) throw new Error("Layer " + item.name + " is missing.");
                if (item.kind === "text") {
                    var src = layer.property("ADBE Text Properties").property("ADBE Text Document");
                    if (src.numKeys || src.value.text !== item.text.replace(/\n/g, "\r")) {
                        throw new Error("Text layer " + item.name + " is not live editable text.");
                    }
                }
            }
        }
        return master;
    }

    return {build: build, verify: verify};
}());
