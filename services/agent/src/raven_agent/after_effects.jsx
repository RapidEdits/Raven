// ravenScene is validated data provided by the Raven service.
function ravenEaseHandle(property, key, incoming, influence) {
    var inType = property.keyInInterpolationType(key);
    var outType = property.keyOutInterpolationType(key);
    var inEase = property.keyInTemporalEase(key);
    var outEase = property.keyOutTemporalEase(key);
    var handle = incoming ? inEase : outEase;
    for (var i = 0; i < handle.length; i++) handle[i] = new KeyframeEase(0, influence);
    var bezier = KeyframeInterpolationType.BEZIER;
    property.setInterpolationTypeAtKey(key, incoming ? bezier : inType, incoming ? outType : bezier);
    property.setTemporalAutoBezierAtKey(key, false);
    property.setTemporalContinuousAtKey(key, false);
    property.setTemporalEaseAtKey(key, inEase, outEase);
    property.setInterpolationTypeAtKey(key, incoming ? bezier : inType, incoming ? outType : bezier);
}

(function (scene) {
    var project = app.project;
    var folder = Folder(scene.folder);
    if (!project || !folder.exists) {
        return;
    }
    var restorable = scene.editorial || scene.native_project;
    if (project.dirty || (!project.file && project.numItems)) {
        if (restorable) {
            var blocked = file("unsaved-project.txt");
            if (blocked.open("w")) blocked.close();
        }
        return;
    }
    var previousFile = null;
    if (project.file || project.numItems) {
        if (!restorable || !project.file) return;
        previousFile = project.file;
        project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        project = app.newProject();
    }

    function file(name) {
        return File(folder.fsName + "/" + name);
    }

    function rgb(hex) {
        return [parseInt(hex.substr(1, 2), 16) / 255,
                parseInt(hex.substr(3, 2), 16) / 255,
                parseInt(hex.substr(5, 2), 16) / 255];
    }

    function animate(property, keys, fields, defaults) {
        var values = defaults.slice();
        var samples = [];
        for (var i = 0; i < keys.length; i++) {
            var key = keys[i];
            var supplied = false;
            for (var j = 0; j < fields.length; j++) {
                if (typeof key[fields[j]] === "number") {
                    values[j] = key[fields[j]];
                    supplied = true;
                }
            }
            if (supplied) {
                samples.push({time: key.time, value: values.length === 1 ? values[0] : values.slice()});
            }
        }
        var initial = defaults.length === 1 ? defaults[0] : defaults;
        if (samples.length === 0) {
            property.setValue(initial);
            return;
        }
        if (samples[0].time > 0) {
            property.setValueAtTime(0, initial);
        }
        for (var k = 0; k < samples.length; k++) {
            property.setValueAtTime(samples[k].time, samples[k].value);
        }
        if (property.numKeys > 1) {
            // Scale can expose three components even when the layer itself is 2D.
            var easeCount = fields[0] === "scale" ? property.value.length : 1;
            var ease = [];
            for (var dimension = 0; dimension < easeCount; dimension++) {
                ease.push(new KeyframeEase(0, 52));
            }
            for (var n = 1; n <= property.numKeys; n++) {
                property.setTemporalEaseAtKey(n, ease, ease);
            }
        }
    }

    function addText(comp, item) {
        var layer = comp.layers.addText(item.text.replace(/\n/g, "\r"));
        var source = layer.property("ADBE Text Properties").property("ADBE Text Document");
        var text = source.value;
        text.font = item.weight === "bold" ? "Arial-BoldMT" : "ArialMT";
        text.fontSize = item.font_size;
        text.fillColor = rgb(item.color);
        text.justification = ParagraphJustification.CENTER_JUSTIFY;
        source.setValue(text);
        centerText(layer);
        return layer;
    }

    function centerText(layer) {
        var bounds = layer.sourceRectAtTime(0, false);
        layer.property("ADBE Transform Group").property("ADBE Anchor Point")
            .setValue([bounds.left + bounds.width / 2, bounds.top + bounds.height / 2]);
    }

    function addShape(comp, item) {
        var layer = comp.layers.addShape();
        var group = layer.property("ADBE Root Vectors Group").addProperty("ADBE Vector Group");
        var contents = group.property("ADBE Vectors Group");
        var rect = item.kind === "rectangle";
        var shape = contents.addProperty(rect ? "ADBE Vector Shape - Rect" : "ADBE Vector Shape - Ellipse");
        shape.property(rect ? "ADBE Vector Rect Size" : "ADBE Vector Ellipse Size").setValue(item.size);
        var fill = contents.addProperty("ADBE Vector Graphic - Fill");
        fill.property("ADBE Vector Fill Color").setValue(rgb(item.color));
        return layer;
    }

    function animateLayer(layer, item, replaceKeys) {
        var transform = layer.property("ADBE Transform Group");
        var position = transform.property("ADBE Position");
        var scale = transform.property("ADBE Scale");
        var opacity = transform.property("ADBE Opacity");
        var rotation = transform.property("ADBE Rotate Z");
        if (replaceKeys) {
            var properties = [position, scale, opacity, rotation];
            for (var i = 0; i < properties.length; i++) {
                while (properties[i].numKeys > 0) {
                    properties[i].removeKey(properties[i].numKeys);
                }
            }
        }
        animate(position, item.keys, ["x", "y"], [scene.width / 2, scene.height / 2]);
        animate(scale, item.keys, ["scale", "scale"], [100, 100]);
        animate(opacity, item.keys, ["opacity"], [100]);
        animate(rotation, item.keys, ["rotation"], [0]);
    }

    function createComposition() {
        var comp = project.items.addComp(scene.title, scene.width, scene.height, 1, scene.seconds, scene.fps);
        comp.layers.addSolid(rgb(scene.background), "Background", scene.width, scene.height, 1, scene.seconds);
        for (var i = 0; i < scene.layers.length; i++) {
            var item = scene.layers[i];
            var layer = item.kind === "text" ? addText(comp, item) : addShape(comp, item);
            layer.name = item.name || item.text || item.kind;
            animateLayer(layer, item, false);
        }
        return comp;
    }

    function reviseComposition() {
        var comp = null;
        for (var n = 1; n <= project.numItems; n++) {
            var existing = project.item(n);
            if (existing instanceof CompItem) {
                if (comp) {
                    throw new Error("Expected one composition in the saved project.");
                }
                comp = existing;
            }
        }
        if (!comp || comp.numLayers !== scene.layers.length + 1 || project.renderQueue.numItems !== 0) {
            throw new Error("The saved project does not match the scene.");
        }
        comp.name = scene.title;
        var previousDuration = comp.duration;
        if (Math.abs(previousDuration - scene.seconds) > 0.001) {
            comp.duration = scene.seconds;
            comp.workAreaStart = 0;
            comp.workAreaDuration = scene.seconds;
            for (var l = 1; l <= comp.numLayers; l++) {
                var layer = comp.layer(l);
                if (Math.abs(layer.outPoint - previousDuration) < 0.001) {
                    layer.outPoint = scene.seconds;
                }
            }
        }
        for (var i = 0; i < scene.edit.text_layers.length; i++) {
            var textIndex = scene.edit.text_layers[i];
            var textLayer = comp.layer(scene.layers.length - textIndex + 1);
            var item = scene.layers[textIndex - 1];
            var source = textLayer.property("ADBE Text Properties").property("ADBE Text Document");
            var text = source.value;
            text.text = item.text.replace(/\n/g, "\r");
            source.setValue(text);
            textLayer.name = item.name || item.text;
            centerText(textLayer);
        }
        for (var j = 0; j < scene.edit.timing_layers.length; j++) {
            var index = scene.edit.timing_layers[j];
            animateLayer(comp.layer(scene.layers.length - index + 1), scene.layers[index - 1], true);
        }
        return comp;
    }

    var stage = "composition";
    app.beginSuppressDialogs();
    try {
        var comp;
        var easingChanges = [];
        if (scene.edit || scene.inspect || scene.imported_edit) {
            stage = "open";
            var opened = app.open(file("source.aep"));
            if (!opened) {
                throw new Error("Could not open the saved project copy.");
            }
            project = opened;
            if (scene.inspect) {
                stage = "inspection";
                ravenImported.inspect(project, scene.inspect, file("inspection.aep"));
                return;
            }
            stage = "edit";
            comp = scene.imported_edit ? ravenImported.revise(project, scene.imported_edit, easingChanges) : reviseComposition();
            if (scene.imported_edit && ravenImported.missingMedia(comp, {})) {
                stage = "media";
                throw new Error("The selected composition has missing media.");
            }
        } else if (scene.native_project) {
            stage = "build";
            comp = ravenProject.build(project, scene);
        } else if (scene.editorial) {
            comp = ravenEditorial.build(project, scene, addText);
        } else {
            comp = createComposition();
        }
        comp.openInViewer();
        stage = "save";
        project.save(file("started.aep"));
        stage = "queue";
        var paused = [];
        for (var q = 1; q <= project.renderQueue.numItems; q++) {
            var other = project.renderQueue.item(q);
            if (other.render) {
                other.render = false;
                paused.push(other);
            }
        }
        var queued = project.renderQueue.items.add(comp);
        queued.timeSpanStart = 0;
        queued.timeSpanDuration = comp.duration;
        queued.outputModule(1).file = file("render.avi");
        stage = "render";
        project.renderQueue.render();
        if (queued.status !== RQItemStatus.DONE) {
            throw new Error("The render queue did not finish.");
        }
        queued.remove();
        for (var p = 0; p < paused.length; p++) paused[p].render = true;
        stage = "save";
        project.save(file("project.aep"));
        if (scene.editorial) {
            stage = "verification";
            project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            project = app.open(file("project.aep"));
            ravenEditorial.verify(project, scene);
            project.save(file("verified.aep"));
        }
        if (scene.native_project) {
            stage = "verification";
            project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            project = app.open(file("project.aep"));
            ravenProject.verify(project, scene);
        }
        if (scene.revision_inventory) {
            stage = "inspection";
            ravenImported.inspect(project, scene.revision_inventory, file("inspection.aep"), easingChanges);
        }
    } catch (err) {
        if (folder.exists) {
            var line = parseInt(err.line, 10) || 0;
            if (restorable) {
                var diagnostic = file("native-error.txt");
                if (diagnostic.open("w")) {
                    diagnostic.writeln(stage + " at line " + line + "\n" + err.toString());
                    diagnostic.close();
                }
            }
            project.save(file("failed-" + stage + "-" + line + ".aep"));
        }
    } finally {
        project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        if (previousFile) app.open(previousFile);
        app.endSuppressDialogs(false);
    }
}(ravenScene));
