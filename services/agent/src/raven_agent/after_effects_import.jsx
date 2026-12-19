// Native project inspection and edits for user-selected AEP files.
var ravenImported = (function () {
    var transformNames = {
        position: "ADBE Position", scale: "ADBE Scale", opacity: "ADBE Opacity", rotation: "ADBE Rotate Z"
    };
    function json(value) {
        if (value === null) return "null";
        if (typeof value === "string") {
            return '"' + value.replace(/["\\\x00-\x1f]/g, function (c) {
                return "\\u" + ("000" + c.charCodeAt(0).toString(16)).slice(-4);
            }) + '"';
        }
        if (typeof value !== "object") return String(value);
        var parts = [];
        if (value instanceof Array) {
            for (var i = 0; i < value.length; i++) parts.push(json(value[i]));
            return "[" + parts.join(",") + "]";
        }
        for (var key in value) {
            if (value.hasOwnProperty(key)) parts.push(json(key) + ":" + json(value[key]));
        }
        return "{" + parts.join(",") + "}";
    }

    function textSource(layer) {
        var group = layer.property("ADBE Text Properties");
        return group ? group.property("ADBE Text Document") : null;
    }

    function normalizedTime(time) {
        return Math.round(time * 1000000) / 1000000;
    }

    function transforms(layer) {
        var group = layer.property("ADBE Transform Group");
        var data = {properties: [], times: []};
        if (!group) return data;
        var seen = {};
        for (var i = 1; i <= group.numProperties; i++) {
            var p = group.property(i);
            if (p.propertyType != PropertyType.PROPERTY || !p.numKeys) continue;
            if (p.expressionEnabled) return null;
            data.properties.push(p);
            for (var k = 1; k <= p.numKeys; k++) {
                if (p.isSpatial && p.keyRoving(k)) return null;
                var time = normalizedTime(p.keyTime(k));
                if (!seen[time]) {
                    seen[time] = true;
                    data.times.push(time);
                }
            }
        }
        data.times.sort(function (a, b) { return a - b; });
        return data.times.length <= 120 ? data : null;
    }

    function channelTimes(layer, animation) {
        var group = layer.property("ADBE Transform Group");
        var channels = {};
        if (!group || !animation) return channels;
        for (var name in transformNames) {
            var property = group.property(transformNames[name]);
            if (!property || property.numKeys < 2) continue;
            channels[name] = [];
            for (var i = 1; i <= property.numKeys; i++) channels[name].push(normalizedTime(property.keyTime(i)));
        }
        return channels;
    }

    function inventory(project, token, easingChanges) {
        var result = {token: token, compositions: [], missing_footage: [], easing_changes: easingChanges || []};
        for (var i = 1; i <= project.numItems; i++) {
            var comp = project.item(i);
            if (!(comp instanceof CompItem)) {
                if (comp instanceof FootageItem && comp.footageMissing && result.missing_footage.length < 50) {
                    result.missing_footage.push(comp.name.substr(0, 256));
                }
                continue;
            }
            if (comp.numLayers > 250 || result.compositions.length >= 60) {
                throw new Error("The project exceeds Raven's composition and layer inventory limits.");
            }
            var summary = {id: comp.id, name: comp.name.substr(0, 256), width: comp.width, height: comp.height,
                           fps: comp.frameRate, seconds: comp.duration, layers: []};
            for (var number = 1; number <= comp.numLayers; number++) {
                var layer = comp.layer(comp.numLayers - number + 1);
                var source = textSource(layer);
                var editable = !!source && !source.numKeys && !source.expressionEnabled;
                var animation = transforms(layer);
                summary.layers.push({layer_number: number, name: layer.name.substr(0, 256),
                                     text: editable ? source.value.text.substr(0, 1000) : null,
                                     text_editable: editable, key_times: animation ? animation.times : null,
                                     transform_keys: channelTimes(layer, animation)});
            }
            result.compositions.push(summary);
        }
        return result;
    }

    function inspect(project, token, destination, easingChanges) {
        var data = json(inventory(project, token, easingChanges))
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        // Put the inventory into a native save of the temporary inspection project.
        project.xmpPacket = '<x:xmpmeta xmlns:x="adobe:ns:meta/">' +
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">' +
            '<rdf:Description rdf:about="" xmlns:rvn="urn:raven:after-effects:inspection:1">' +
            '<rvn:manifest>' + data + '</rvn:manifest></rdf:Description></rdf:RDF></x:xmpmeta>';
        project.save(destination);
    }

    function easeSegment(comp, edit) {
        var layer = comp.layer(comp.numLayers - edit.layer + 1);
        var group = layer.property("ADBE Transform Group");
        var property = group && group.property(transformNames[edit.property]);
        if (!property || property.numKeys < 2 || property.expressionEnabled) {
            throw new Error("The selected transform property cannot be eased.");
        }
        var start = property.nearestKeyIndex(edit.start);
        var end = property.nearestKeyIndex(edit.end);
        if (end !== start + 1 || Math.abs(property.keyTime(start) - edit.start) >= 0.0002 ||
                Math.abs(property.keyTime(end) - edit.end) >= 0.0002 ||
                property.keyOutInterpolationType(start) == KeyframeInterpolationType.HOLD ||
                property.keyInInterpolationType(end) == KeyframeInterpolationType.HOLD ||
                (property.isSpatial && (property.keyRoving(start) || property.keyRoving(end)))) {
            throw new Error("Choose adjacent, editable transform keys for easing.");
        }
        var beforeOut = property.keyOutTemporalEase(start)[0].influence;
        var beforeIn = property.keyInTemporalEase(end)[0].influence;
        ravenEaseHandle(property, start, false, edit.out_influence);
        ravenEaseHandle(property, end, true, edit.in_influence);
        var afterOut = property.keyOutTemporalEase(start);
        var afterIn = property.keyInTemporalEase(end);
        for (var i = 0; i < afterOut.length; i++) {
            if (Math.abs(afterOut[i].influence - edit.out_influence) > 0.01 || Math.abs(afterOut[i].speed) > 0.01) {
                throw new Error("After Effects did not keep the requested outgoing easing.");
            }
        }
        for (var j = 0; j < afterIn.length; j++) {
            if (Math.abs(afterIn[j].influence - edit.in_influence) > 0.01 || Math.abs(afterIn[j].speed) > 0.01) {
                throw new Error("After Effects did not keep the requested incoming easing.");
            }
        }
        return {composition: comp.id, layer: edit.layer, property: edit.property,
                start: normalizedTime(property.keyTime(start)), end: normalizedTime(property.keyTime(end)),
                before_out_influence: beforeOut, before_in_influence: beforeIn,
                out_influence: afterOut[0].influence, in_influence: afterIn[0].influence};
    }

    function retime(layer, times) {
        var animation = transforms(layer);
        if (!animation || !animation.times.length || times.length !== animation.times.length) {
            throw new Error("The layer no longer matches the inspected keyframes.");
        }
        var mapping = {};
        for (var i = 0; i < times.length; i++) mapping[animation.times[i]] = times[i];
        for (var j = 0; j < animation.properties.length; j++) {
            var p = animation.properties[j];
            var keys = [];
            for (var k = 1; k <= p.numKeys; k++) {
                var inType = p.keyInInterpolationType(k);
                var outType = p.keyOutInterpolationType(k);
                var bezier = inType == KeyframeInterpolationType.BEZIER || outType == KeyframeInterpolationType.BEZIER;
                var key = {time: mapping[normalizedTime(p.keyTime(k))], value: p.keyValue(k), inType: inType, outType: outType};
                if (bezier) {
                    key.ease = {inward: p.keyInTemporalEase(k), outward: p.keyOutTemporalEase(k)};
                    if (inType == outType) {
                        key.ease.continuous = p.keyTemporalContinuous(k);
                        key.ease.automatic = p.keyTemporalAutoBezier(k);
                    }
                }
                if (p.isSpatial) {
                    key.spatial = {inward: p.keyInSpatialTangent(k), outward: p.keyOutSpatialTangent(k),
                                   continuous: p.keySpatialContinuous(k), automatic: p.keySpatialAutoBezier(k)};
                }
                keys.push(key);
            }
            while (p.numKeys) p.removeKey(p.numKeys);
            for (var n = 0; n < keys.length; n++) p.setValueAtTime(keys[n].time, keys[n].value);
            if (p.numKeys !== keys.length) throw new Error("New keyframes are too close for After Effects.");
            for (var m = 0; m < keys.length; m++) {
                var saved = keys[m];
                var index = m + 1;
                if (saved.ease) p.setTemporalEaseAtKey(index, saved.ease.inward, saved.ease.outward);
                p.setInterpolationTypeAtKey(index, saved.inType, saved.outType);
                if (saved.ease && typeof saved.ease.continuous !== "undefined") {
                    p.setTemporalContinuousAtKey(index, saved.ease.continuous);
                    p.setTemporalAutoBezierAtKey(index, saved.ease.automatic);
                }
                if (saved.spatial) {
                    p.setSpatialTangentsAtKey(index, saved.spatial.inward, saved.spatial.outward);
                    p.setSpatialContinuousAtKey(index, saved.spatial.continuous);
                    p.setSpatialAutoBezierAtKey(index, saved.spatial.automatic);
                }
            }
        }
    }

    function missingMedia(comp, seen) {
        if (seen[comp.id]) return false;
        seen[comp.id] = true;
        for (var i = 1; i <= comp.numLayers; i++) {
            var source = comp.layer(i).source;
            if (source instanceof FootageItem && source.footageMissing) return true;
            if (source instanceof CompItem && missingMedia(source, seen)) return true;
        }
        return false;
    }

    function revise(project, edit, easingChanges) {
        var comp = project.itemByID(edit.composition);
        if (!(comp instanceof CompItem)) throw new Error("The selected composition is missing.");
        comp.name = edit.title;
        var oldDuration = comp.duration;
        if (Math.abs(oldDuration - edit.seconds) > 0.000001) {
            comp.duration = edit.seconds;
            for (var l = 1; l <= comp.numLayers; l++) {
                var layer = comp.layer(l);
                if (Math.abs(layer.outPoint - oldDuration) < 0.001 && layer.inPoint < edit.seconds) {
                    layer.outPoint = edit.seconds;
                }
            }
        }
        for (var i = 0; i < edit.text_edits.length; i++) {
            var change = edit.text_edits[i];
            var source = textSource(comp.layer(comp.numLayers - change.layer + 1));
            if (!source || source.numKeys || source.expressionEnabled) throw new Error("The text layer is no longer editable.");
            var document = source.value;
            document.text = change.text.replace(/\n/g, "\r");
            source.setValue(document);
        }
        for (var j = 0; j < edit.timing_edits.length; j++) {
            var timing = edit.timing_edits[j];
            retime(comp.layer(comp.numLayers - timing.layer + 1), timing.key_times);
        }
        for (var k = 0; k < edit.easing_edits.length; k++) {
            easingChanges.push(easeSegment(comp, edit.easing_edits[k]));
        }
        if (edit.render && edit.render !== comp.id) {
            var output = project.itemByID(edit.render);
            if (!(output instanceof CompItem)) throw new Error("The composition to render is missing.");
            return output;
        }
        return comp;
    }

    return {inspect: inspect, revise: revise, missingMedia: missingMedia};
}());
