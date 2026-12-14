/*
 * BeepBox Studio audio exporter. Injected into the editor page by app/main.py.
 *
 * Works with BeepBox, JummBox, UltraBox and Slarmoo's Box: it builds a Song from the
 * page's URL hash and renders it with the box's own `beepbox.Synth`, then keeps the
 * encoded file in memory (window.__studioExport.bytes) for Python to pull out in
 * base64 chunks. Nothing here touches the network.
 *
 * The parameter object at the very bottom is substituted by Python before injection:
 * {format: "wav"|"mp3", loops, intro, outro, kbps}.
 */
(function (params) {
    const S = window.__studioExport = {
        state: "running", progress: 0, message: "Preparing…", error: "", cancel: false, bytes: null,
    };
    S.status = () => JSON.stringify({
        state: S.state, progress: S.progress, message: S.message, error: S.error,
        size: S.bytes ? S.bytes.length : 0,
    });
    S.chunk = (index, size) => {
        const part = S.bytes.subarray(index * size, (index + 1) * size);
        let binary = "";
        for (let i = 0; i < part.length; i += 8192) {
            binary += String.fromCharCode.apply(null, part.subarray(i, i + 8192));
        }
        return btoa(binary);
    };
    S.release = () => { S.bytes = null; };

    const yieldToBrowser = () => new Promise((resolve) => setTimeout(resolve, 0));
    const toInt16 = (f) => Math.floor(Math.max(-1, Math.min(1, f)) * 32767);

    async function render(song, sampleRate, weight) {
        const B = window.beepbox;
        const synth = new B.Synth(song);
        synth.samplesPerSecond = sampleRate;
        synth.loopRepeatCount = params.loops - 1;
        if (!params.intro) {
            for (let i = 0; i < song.loopStart; i++) synth.goToNextBar();
        }
        // JummBox-family boxes need these (modulators); upstream BeepBox doesn't have them.
        if (typeof synth.initModFilters === "function") synth.initModFilters(song);
        if (typeof synth.computeLatestModValues === "function") synth.computeLatestModValues();
        if (typeof synth.warmUpSynthesizer === "function") synth.warmUpSynthesizer(song);

        let total;
        if (typeof synth.getTotalSamples === "function") {
            total = synth.getTotalSamples(params.intro, params.outro, synth.loopRepeatCount);
        } else {
            total = Math.ceil(synth.getSamplesPerBar() * synth.getTotalBars(params.intro, params.outro));
        }
        if (!(total > 0)) throw new Error("The song has no length to render.");

        const left = new Float32Array(total), right = new Float32Array(total);
        const chunk = sampleRate * 2;
        if ("renderingSong" in synth) synth.renderingSong = true;
        for (let done = 0; done < total;) {
            if (S.cancel) return null;
            const n = Math.min(chunk, total - done);
            const tl = new Float32Array(n), tr = new Float32Array(n);
            synth.synthesize(tl, tr, n);
            left.set(tl, done);
            right.set(tr, done);
            done += n;
            S.progress = (done / total) * weight;
            S.message = "Rendering…";
            await yieldToBrowser();
        }
        if ("renderingSong" in synth) synth.renderingSong = false;
        return { left, right };
    }

    function encodeWav(left, right, sampleRate) {
        const frames = left.length, channels = 2, bytes = 2;
        const dataSize = frames * channels * bytes;
        const buffer = new ArrayBuffer(44 + dataSize);
        const v = new DataView(buffer);
        let o = 0;
        v.setUint32(o, 0x52494646, false); o += 4;            // "RIFF"
        v.setUint32(o, 36 + dataSize, true); o += 4;
        v.setUint32(o, 0x57415645, false); o += 4;            // "WAVE"
        v.setUint32(o, 0x666D7420, false); o += 4;            // "fmt "
        v.setUint32(o, 16, true); o += 4;
        v.setUint16(o, 1, true); o += 2;                      // PCM
        v.setUint16(o, channels, true); o += 2;
        v.setUint32(o, sampleRate, true); o += 4;
        v.setUint32(o, sampleRate * channels * bytes, true); o += 4;
        v.setUint16(o, channels * bytes, true); o += 2;
        v.setUint16(o, 16, true); o += 2;
        v.setUint32(o, 0x64617461, false); o += 4;            // "data"
        v.setUint32(o, dataSize, true); o += 4;
        for (let i = 0; i < frames; i++) {
            v.setInt16(o, toInt16(left[i]), true); o += 2;
            v.setInt16(o, toInt16(right[i]), true); o += 2;
        }
        return new Uint8Array(buffer);
    }

    async function encodeMp3(left, right, sampleRate) {
        const lame = window.lamejs;
        if (!lame) throw new Error("The MP3 encoder (lamejs) is not loaded.");
        const encoder = new lame.Mp3Encoder(2, sampleRate, params.kbps || 192);
        const l = new Int16Array(left.length), r = new Int16Array(right.length);
        for (let i = 0; i < l.length; i++) { l[i] = toInt16(left[i]); r[i] = toInt16(right[i]); }
        const parts = [];
        let size = 0, last = performance.now();
        const block = 1152;
        for (let i = 0; i < l.length; i += block) {
            if (S.cancel) return null;
            const buf = encoder.encodeBuffer(l.subarray(i, i + block), r.subarray(i, i + block));
            if (buf.length > 0) { parts.push(buf); size += buf.length; }
            if (performance.now() - last > 50) {
                last = performance.now();
                S.progress = 0.7 + 0.3 * (i / l.length);
                S.message = "Compressing…";
                await yieldToBrowser();
            }
        }
        const tail = encoder.flush();
        if (tail.length > 0) { parts.push(tail); size += tail.length; }
        const out = new Uint8Array(size);
        let o = 0;
        for (const p of parts) { out.set(p, o); o += p.length; }
        return out;
    }

    (async () => {
        try {
            const B = window.beepbox;
            if (!B || !B.Song || !B.Synth) throw new Error("This box does not expose its synth for export.");
            const hash = String(location.hash || "").replace(/^#/, "");
            const song = new B.Song(hash);
            const mp3 = params.format === "mp3";
            const sampleRate = mp3 ? 44100 : 48000;
            const audio = await render(song, sampleRate, mp3 ? 0.7 : 0.9);
            if (!audio) { S.state = "canceled"; return; }
            S.message = mp3 ? "Compressing…" : "Writing…";
            await yieldToBrowser();
            const bytes = mp3 ? await encodeMp3(audio.left, audio.right, sampleRate)
                              : encodeWav(audio.left, audio.right, sampleRate);
            if (!bytes) { S.state = "canceled"; return; }
            S.bytes = bytes;
            S.progress = 1;
            S.state = "done";
        } catch (e) {
            S.state = "error";
            S.error = String((e && e.message) || e);
        }
    })();
    return "started";
})(__PARAMS__)
