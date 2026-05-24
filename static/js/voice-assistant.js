/**
 * Real-time hands-free voice assistant for MedPulse chatbot.
 * Loop: listen → transcribe (live) → send → speak response → listen again.
 */
(function (window) {
    const SPEECH_LANG = {
        en: 'en-US', hi: 'hi-IN', es: 'es-ES', fr: 'fr-FR', ar: 'ar-SA',
        'zh-CN': 'zh-CN', de: 'de-DE', pt: 'pt-BR', ru: 'ru-RU', ja: 'ja-JP',
        ta: 'ta-IN', te: 'te-IN', bn: 'bn-IN', ur: 'ur-PK'
    };

    const SILENCE_MS = 1400;

    function escapeHtml(text) {
        const d = document.createElement('div');
        d.textContent = text;
        return d.innerHTML;
    }

    window.initVoiceAssistant = function (opts) {
        const {
            sendChatMessage,
            getLang,
            chatBody,
            getTime
        } = opts;

        const overlay = document.getElementById('voice-overlay');
        const orb = document.getElementById('voice-orb');
        const statusEl = document.getElementById('voice-status');
        const transcriptEl = document.getElementById('voice-transcript');
        const canvas = document.getElementById('voice-visualizer');
        const triggerBtn = document.getElementById('voice-assistant-btn');
        const closeBtn = document.getElementById('voice-close');
        const headerSub = document.getElementById('header-subtitle');

        if (!overlay || !triggerBtn) return null;

        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SpeechRec) {
            triggerBtn.addEventListener('click', () => {
                alert('Voice assistant requires Chrome or Edge (Web Speech API).');
            });
            return null;
        }

        let active = false;
        let state = 'idle';
        let recognition = null;
        let silenceTimer = null;
        let pendingTranscript = '';
        let interimTranscript = '';
        let audioCtx = null;
        let analyser = null;
        let micStream = null;
        let animFrame = null;
        let shouldRestartListen = false;

        function setState(next) {
            state = next;
            orb.className = 'voice-orb state-' + next;
            overlay.classList.toggle('state-listening', next === 'listening');
            overlay.classList.toggle('state-processing', next === 'processing');
            overlay.classList.toggle('state-speaking', next === 'speaking');

            const labels = {
                idle: 'Ready',
                listening: 'Listening… speak now',
                processing: 'Thinking…',
                speaking: 'Speaking…'
            };
            statusEl.textContent = labels[next] || next;
            if (headerSub) {
                headerSub.textContent = active ? 'Voice assistant active' : 'Ask me anything!';
            }
        }

        function updateTranscriptDisplay() {
            const full = (pendingTranscript + ' ' + interimTranscript).trim();
            transcriptEl.textContent = full || (state === 'listening' ? '…' : '');
        }

        function clearSilenceTimer() {
            if (silenceTimer) {
                clearTimeout(silenceTimer);
                silenceTimer = null;
            }
        }

        function scheduleSubmit() {
            clearSilenceTimer();
            silenceTimer = setTimeout(() => {
                const text = (pendingTranscript + ' ' + interimTranscript).trim();
                if (!text || state !== 'listening' || !active) return;
                submitUtterance(text);
            }, SILENCE_MS);
        }

        function buildRecognition() {
            const r = new SpeechRec();
            r.continuous = true;
            r.interimResults = true;
            r.maxAlternatives = 1;

            r.onstart = () => {
                if (active && state === 'listening') {
                    setState('listening');
                }
            };

            r.onresult = (e) => {
                if (state !== 'listening') return;
                interimTranscript = '';
                for (let i = e.resultIndex; i < e.results.length; i++) {
                    const part = e.results[i][0].transcript;
                    if (e.results[i].isFinal) {
                        pendingTranscript += (pendingTranscript ? ' ' : '') + part.trim();
                    } else {
                        interimTranscript += part;
                    }
                }
                updateTranscriptDisplay();
                if (pendingTranscript || interimTranscript) scheduleSubmit();
            };

            r.onerror = (e) => {
                if (e.error === 'no-speech' || e.error === 'aborted') return;
                if (e.error === 'not-allowed') {
                    statusEl.textContent = 'Microphone permission denied';
                    stop();
                    return;
                }
                console.warn('Speech recognition:', e.error);
            };

            r.onend = () => {
                if (!active) return;
                if (shouldRestartListen && state === 'listening') {
                    try { r.start(); } catch (err) { /* already started */ }
                }
            };

            return r;
        }

        function startVisualizer() {
            if (!canvas) return;
            const ctx = canvas.getContext('2d');
            const w = canvas.width;
            const h = canvas.height;

            function draw() {
                if (!active || !analyser) return;
                animFrame = requestAnimationFrame(draw);
                const data = new Uint8Array(analyser.frequencyBinCount);
                analyser.getByteFrequencyData(data);
                ctx.clearRect(0, 0, w, h);
                const bars = 32;
                const step = Math.floor(data.length / bars);
                const barW = w / bars - 2;
                for (let i = 0; i < bars; i++) {
                    const v = data[i * step] / 255;
                    const barH = Math.max(4, v * h * 0.85);
                    const x = i * (barW + 2);
                    const grad = ctx.createLinearGradient(0, h, 0, h - barH);
                    grad.addColorStop(0, 'rgba(66, 153, 225, 0.35)');
                    grad.addColorStop(1, 'rgba(72, 187, 120, 0.95)');
                    ctx.fillStyle = grad;
                    ctx.fillRect(x, h - barH, barW, barH);
                }
            }
            draw();
        }

        async function startMic() {
            try {
                micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
                audioCtx = new (window.AudioContext || window.webkitAudioContext)();
                const source = audioCtx.createMediaStreamSource(micStream);
                analyser = audioCtx.createAnalyser();
                analyser.fftSize = 128;
                source.connect(analyser);
                startVisualizer();
            } catch (err) {
                console.warn('Mic visualizer:', err);
            }
        }

        function stopMic() {
            if (animFrame) cancelAnimationFrame(animFrame);
            animFrame = null;
            if (micStream) {
                micStream.getTracks().forEach(t => t.stop());
                micStream = null;
            }
            if (audioCtx) {
                audioCtx.close().catch(() => {});
                audioCtx = null;
            }
            analyser = null;
        }

        function applySpeechLang() {
            const code = getLang ? getLang() : 'en';
            recognition.lang = SPEECH_LANG[code] || 'en-US';
        }

        function startListening() {
            if (!active || state === 'processing' || state === 'speaking') return;
            pendingTranscript = '';
            interimTranscript = '';
            updateTranscriptDisplay();
            setState('listening');
            shouldRestartListen = true;
            applySpeechLang();
            try {
                recognition.start();
            } catch (err) {
                recognition.stop();
                setTimeout(() => {
                    if (active && state === 'listening') {
                        try { recognition.start(); } catch (e) { /* ignore */ }
                    }
                }, 200);
            }
        }

        function stopListening() {
            shouldRestartListen = false;
            clearSilenceTimer();
            try { recognition.stop(); } catch (err) { /* ignore */ }
        }

        function speakText(text, onDone) {
            if (!window.speechSynthesis) {
                onDone();
                return;
            }
            setState('speaking');
            stopListening();
            window.speechSynthesis.cancel();
            const utt = new SpeechSynthesisUtterance(text.replace(/<[^>]+>/g, ''));
            const code = getLang ? getLang() : 'en';
            utt.lang = SPEECH_LANG[code] || 'en-US';
            utt.rate = 1.02;
            utt.pitch = 1;
            utt.onend = () => onDone();
            utt.onerror = () => onDone();
            window.speechSynthesis.speak(utt);
        }

        function submitUtterance(text) {
            clearSilenceTimer();
            stopListening();
            setState('processing');
            pendingTranscript = '';
            interimTranscript = '';
            transcriptEl.textContent = text;

            sendChatMessage(text, {
                voiceMode: true,
                onSuccess: (response) => {
                    if (!active) return;
                    speakText(response, () => {
                        if (active) startListening();
                    });
                },
                onError: () => {
                    if (!active) return;
                    speakText('Sorry, something went wrong. Please try again.', () => {
                        if (active) startListening();
                    });
                }
            });
        }

        function start() {
            if (active) return;
            active = true;
            triggerBtn.classList.add('active');
            overlay.classList.add('visible');
            overlay.setAttribute('aria-hidden', 'false');
            recognition = buildRecognition();
            setState('listening');
            startMic();
            startListening();

            speakText('Voice assistant ready. How can I help with your health today?', () => {
                if (active) startListening();
            });
        }

        function stop() {
            active = false;
            shouldRestartListen = false;
            clearSilenceTimer();
            stopListening();
            stopMic();
            window.speechSynthesis && window.speechSynthesis.cancel();
            overlay.classList.remove('visible', 'state-listening', 'state-processing', 'state-speaking');
            overlay.setAttribute('aria-hidden', 'true');
            triggerBtn.classList.remove('active');
            transcriptEl.textContent = '';
            setState('idle');
            if (headerSub) headerSub.textContent = 'Ask me anything!';
        }

        triggerBtn.addEventListener('click', () => {
            if (active) stop();
            else start();
        });
        closeBtn.addEventListener('click', stop);

        return { start, stop, isActive: () => active };
    };
})(window);
