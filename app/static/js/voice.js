(() => {
  const start = document.getElementById('voice-start');
  const stop = document.getElementById('voice-stop');
  const status = document.getElementById('voice-status');
  if (!start || !stop || !status) return;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    start.disabled = true;
    status.textContent = 'Voice recording is unavailable in this browser.';
    return;
  }
  let recorder;
  let stream;
  let timer;
  let chunks = [];
  function cleanUp() {
    clearTimeout(timer);
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null;
    start.disabled = false;
    stop.hidden = true;
  }
  start.addEventListener('click', async () => {
    start.disabled = true;
    status.textContent = 'Requesting microphone access…';
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio: true});
      const types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
      const mimeType = types.find((type) => MediaRecorder.isTypeSupported(type));
      recorder = new MediaRecorder(stream, mimeType ? {mimeType} : undefined);
      chunks = [];
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => { status.textContent = 'Recording failed. Please try again.'; cleanUp(); };
      recorder.onstop = async () => {
        cleanUp();
        if (!chunks.length) { status.textContent = 'No audio was recorded.'; return; }
        const blob = new Blob(chunks, {type: recorder.mimeType || 'audio/webm'});
        const mime = blob.type.split(';')[0];
        const extension = mime === 'audio/mp4' ? 'm4a' : mime === 'audio/ogg' ? 'ogg' : 'webm';
        const body = new FormData();
        body.append('audio', blob, `capture.${extension}`);
        status.textContent = 'Transcribing locally…';
        try {
          const response = await fetch('/api/voice/transcribe', {method: 'POST', body});
          const data = await response.json();
          if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Transcription failed');
          window.showCapturePreview(data, 'voice');
          status.textContent = 'Transcript ready. Edit the text or fields before saving.';
          document.getElementById('capture-text').focus();
        } catch (error) { status.textContent = error.message || 'Transcription failed. Please try again.'; }
      };
      recorder.start();
      stop.hidden = false;
      status.textContent = 'Recording… Speak naturally, then stop.';
      timer = setTimeout(() => { if (recorder.state === 'recording') recorder.stop(); }, 90000);
    } catch (error) {
      status.textContent = error.name === 'NotAllowedError'
        ? 'Microphone access was denied. Allow it in your browser settings to record.'
        : 'Microphone access failed. Please try again.';
      cleanUp();
    }
  });
  stop.addEventListener('click', () => {
    if (recorder?.state === 'recording') recorder.stop();
  });
})();
