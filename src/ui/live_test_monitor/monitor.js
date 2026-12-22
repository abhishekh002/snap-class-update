import {createObjectCheck, MIN_OBJECT_SCORE} from "./object_check.js";

// Device and proctor checks stay on this page. Only the verification frame is sent to SmartClass.
export function createMonitor({ verify, interrupted, warn }) {
  const video = document.getElementById("preview");
  const status = document.getElementById("status");
  const phase = document.getElementById("phase");
  const start = document.getElementById("start");
  const parentWindow = window.parent;
  const parentDocument = parentWindow.document;
  const setStatus = (message, loading = false) => {
    status.textContent = message;
    status.className = loading ? "loading" : "";
  };

  // Fetch static model files while the native permission dialogs are open.
  // No device input is read here. Vision initialization still requires full screen.
  let preparation;
  let assetController;
  const prepareChecks = () => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 45000);
    assetController = controller;
    const fetchModel = async url => {
      const response = await fetch(url, {
        signal: controller.signal, credentials: "omit", referrerPolicy: "no-referrer"
      });
      if (!response.ok) throw new Error("An exam check could not download. Check your connection and retry.");
      return new Uint8Array(await response.arrayBuffer());
    };
    const tasks = import("https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.32/vision_bundle.mjs")
      .then(async api => ({
        api,
        vision: await api.FilesetResolver.forVisionTasks(
          "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.32/wasm"
        )
      }));
    // Handle errors immediately even if the user is still granting access.
    return Promise.all([
      tasks,
      fetchModel("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"),
      fetchModel("https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"),
      fetchModel("https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite"),
    ]).catch(error => {
      const aborted = controller.signal.aborted;
      controller.abort();
      return { error: aborted ? new Error("Exam checks timed out. Check your connection and retry.") : error };
    }).finally(() => clearTimeout(timeout));
  };

  let stream, displayStream, recognizer, audioContext, audioAnalyser;
  let objectDetector, landmarker, poseLandmarker;
  let motionTimer, audioCheckTimer, calibrationTimeout, listeners;
  let active = false, starting = false, verifying = false, stopped = true;
  let voiceActivitySince = null;
  let warningCount = 0, nextWarningAt = 0;

  const stop = () => {
    active = starting = verifying = false;
    stopped = true;
    listeners?.abort();
    assetController?.abort();
    preparation = null;
    clearInterval(motionTimer);
    clearInterval(audioCheckTimer);
    clearTimeout(calibrationTimeout);
    if (audioContext && audioContext.state !== "closed") audioContext.close().catch(() => {});
    if (recognizer) {
      recognizer.onend = recognizer.onerror = recognizer.onresult = recognizer.onstart = null;
      try { recognizer.stop(); } catch {}
    }
    for (const model of [landmarker, poseLandmarker, objectDetector]) {
      try { model?.close(); } catch {}
    }
    landmarker = poseLandmarker = objectDetector = recognizer = null;
    for (const source of [displayStream, stream]) source?.getTracks().forEach(track => track.stop());
    stream = displayStream = null;
    video.srcObject = null;
    video.hidden = true;
    if (parentDocument.fullscreenElement) parentDocument.exitFullscreen().catch(() => {});
  };

  const retry = message => {
    stop();
    phase.textContent = "Try again";
    setStatus(message);
    status.className = "error";
    start.textContent = "Retry setup";
    start.disabled = false;
    document.getElementById("back").disabled = false;
  };
  const cancel = reason => {
    if (stopped) return;
    if (!active && !verifying) {
      retry("Setup interrupted — " + reason + ". Please try again.");
      return;
    }
    stop();
    interrupted(reason);
  };
  const reportDisturbance = (reason, guidance = "") => {
    if (!active || stopped || Date.now() < nextWarningAt) return;
    nextWarningAt = Date.now() + 6000;
    if (warningCount < 3) warn(++warningCount, guidance ? reason + ". " + guidance : reason);
    else cancel(reason + " continued after three warnings");
  };

  const startMicrophoneActivityCheck = () => {
    const AudioContextClass = parentWindow.AudioContext || parentWindow.webkitAudioContext;
    if (!AudioContextClass || !stream) return;
    try {
      audioContext = new AudioContextClass();
      audioAnalyser = audioContext.createAnalyser();
      audioAnalyser.fftSize = 1024;
      audioAnalyser.smoothingTimeConstant = 0.15;
      audioContext.createMediaStreamSource(stream).connect(audioAnalyser);
      audioContext.resume().catch(() => {});
      const samples = new Float32Array(audioAnalyser.fftSize);
      audioCheckTimer = setInterval(() => {
        if ((!active && !starting) || stopped || !audioAnalyser) return;
        audioAnalyser.getFloatTimeDomainData(samples);
        let energy = 0;
        let crossings = 0;
        for (let i = 0; i < samples.length; i++) {
          energy += samples[i] * samples[i];
          if (i && ((samples[i] >= 0) !== (samples[i - 1] >= 0))) crossings++;
        }
        const rms = Math.sqrt(energy / samples.length);
        const crossingRate = crossings / samples.length;
        // Sustained mic-level speech/noise catches short utterances even
        // when browser speech recognition misses them or is offline.
        const voiceLikeActivity = rms > 0.018 && crossingRate > 0.015 && crossingRate < 0.32;
        if (voiceLikeActivity) {
          voiceActivitySince ??= Date.now();
          if (Date.now() - voiceActivitySince >= 800) {
            reportDisturbance("Voice or sustained sound detected by microphone");
            voiceActivitySince = Date.now();
          }
        } else {
          voiceActivitySince = null;
        }
      }, 120);
    } catch (_) {
      // Speech recognition remains enabled if Web Audio is unavailable.
    }
  };

  const prepareDevices = async () => {
    if (!navigator.mediaDevices?.getDisplayMedia || !navigator.mediaDevices?.getUserMedia ||
        !parentDocument.documentElement.requestFullscreen) {
      throw new Error("Use a desktop browser with full-screen sharing and camera access over HTTPS or localhost.");
    }
    stopped = false;
    listeners = new AbortController();
    const { signal } = listeners;
    phase.textContent = "Device check";
    setStatus("Choose Entire screen, then allow the camera and microphone.", true);
    let sharing;
    try {
      sharing = navigator.mediaDevices.getDisplayMedia({
        video: {displaySurface:"monitor"}, audio:false, monitorTypeSurfaces:"include",
        selfBrowserSurface:"exclude", preferCurrentTab:false,
      });
    } catch (error) {
      if (error?.name === "NotAllowedError" || error?.name === "PermissionDeniedError") {
        throw new Error("Screen sharing was not granted. Allow screen sharing for this site, then choose Retry setup.");
      }
      throw error;
    }
    preparation = prepareChecks();
    let display;
    try {
      display = await sharing;
    } catch (error) {
      if (error?.name === "NotAllowedError" || error?.name === "PermissionDeniedError") {
        throw new Error("Screen sharing was not granted. Allow screen sharing for this site, then choose Retry setup.");
      }
      throw error;
    }
    if (signal.aborted) { display.getTracks().forEach(t => t.stop()); return; }
    displayStream = display;
    const track = display.getVideoTracks()[0];
    if (!track || track.getSettings().displaySurface !== "monitor") {
      throw new Error("Choose Entire screen instead of a tab or a window.");
    }
    track.addEventListener("ended", () => cancel("screen sharing was stopped"), { signal });
    let devices;
    try {
      devices = await navigator.mediaDevices.getUserMedia({video:{facingMode:"user"}, audio:true});
    } catch (error) {
      if (error?.name === "NotAllowedError" || error?.name === "PermissionDeniedError") {
        throw new Error("Camera and microphone permission was not granted. In your browser site settings, allow both Camera and Microphone, then choose Retry setup.");
      }
      if (error?.name === "NotFoundError" || error?.name === "DevicesNotFoundError") {
        throw new Error("A camera or microphone was not found. Connect both devices, then choose Retry setup.");
      }
      throw error;
    }
    if (signal.aborted) { devices.getTracks().forEach(t => t.stop()); return; }
    stream = devices;
    if (track.readyState !== "live" || !stream.getVideoTracks().length || !stream.getAudioTracks().length) {
      throw new Error("Screen sharing, camera and microphone are all required.");
    }
    for (const device of stream.getTracks()) {
      device.addEventListener("ended", () => cancel("camera or microphone access was stopped"), { signal });
    }
    startMicrophoneActivityCheck();
    video.srcObject = stream;
    video.hidden = false;
    await video.play();
    if (signal.aborted) return;
    phase.textContent = "Camera ready";
    setStatus("Look at the camera. Continue to enter full screen and match your face to your registration.");
    start.disabled = false;
    start.textContent = "Verify face & enter full screen";
  };

  start.addEventListener("click", async () => {
    start.disabled = true;
    try {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRecognition) throw new Error("Speech recognition is required. Use Chrome or Edge on a computer.");
      if (!stream) {
        await prepareDevices();
        return;
      }
      starting = true;
      const { signal } = listeners;
      phase.textContent = "Checking devices";
      setStatus("Entering full screen…", true);
      await parentDocument.documentElement.requestFullscreen();
      if (signal.aborted) return;
      if (!parentDocument.fullscreenElement || displayStream.getVideoTracks()[0]?.readyState !== "live") {
        throw new Error("Full screen and active screen sharing are required.");
      }
      const onPageVisibilityChange = () => {
        if ((active || starting) && parentDocument.visibilityState !== "visible") cancel("you switched away from the test");
      };
      const onParentWindowBlur = () => {
        if ((active || starting) && !parentDocument.hasFocus()) cancel("you switched away from the test window");
      };
      const onParentPageHide = () => {
        if (active || starting) cancel("the test page was closed or left");
      };
      const onFullscreenChange = () => {
        if ((active || starting) && !parentDocument.fullscreenElement) cancel("full-screen mode was exited");
      };
      parentDocument.addEventListener("visibilitychange", onPageVisibilityChange, { signal });
      parentWindow.addEventListener("blur", onParentWindowBlur, { signal });
      parentWindow.addEventListener("pagehide", onParentPageHide, { signal });
      parentDocument.addEventListener("fullscreenchange", onFullscreenChange, { signal });

      setStatus("Preparing camera, movement and object checks…", true);
      const prepared = await preparation;
      if (signal.aborted) return;
      preparation = null;
      if (prepared.error) throw prepared.error;
      const [{ api: { FaceLandmarker, PoseLandmarker, ObjectDetector }, vision },
             faceModel, poseModel, objectModel] = prepared;
      // Initialize in sequence because the tasks share the WASM runtime.
      setStatus("Starting face detection (1 of 3)…", true);
      landmarker = await FaceLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetBuffer: faceModel,
          delegate: "GPU"
        },
        runningMode: "VIDEO",
        numFaces: 2,
        minFaceDetectionConfidence: 0.5,
        minTrackingConfidence: 0.5
      });
      if (signal.aborted) { stop(); return; }
      setStatus("Starting movement detection (2 of 3)…", true);
      poseLandmarker = await PoseLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetBuffer: poseModel,
          delegate: "GPU"
        },
        runningMode: "VIDEO",
        numPoses: 2,
        minPoseDetectionConfidence: 0.55,
        minTrackingConfidence: 0.55
      });
      if (signal.aborted) { stop(); return; }
      setStatus("Starting object detection (3 of 3)…", true);
      objectDetector = await ObjectDetector.createFromOptions(vision, {
        baseOptions: {
          modelAssetBuffer: objectModel,
          delegate: "CPU"
        },
        runningMode: "VIDEO",
        scoreThreshold: MIN_OBJECT_SCORE,
        maxResults: 8
      });
      if (signal.aborted) { stop(); return; }

      setStatus("AI checks are ready. Keep your face in view while camera and voice checks calibrate…", true);
      const reference = { yaw: null, pitch: null };
      const referenceGaze = { x: null };
      let baselineFrames = 0;
      let movementHits = 0;
      const checkObjects = createObjectCheck(objectDetector);
      let bodyMovementHits = 0;
      let torsoBaselineSamples = 0;
      const referenceTorso = { x: null, y: null };
      let missingFaceSince = null;
      let lastVideoTime = -1;
      const startTime = Date.now();
      let faceReady = false;
      let voiceReady = false;
      calibrationTimeout = setTimeout(() => {
        if (!verifying && !active) retry("Camera or voice checks timed out. Check your permissions and try again.");
      }, 35000);
      const activateWhenReady = () => {
        if (!faceReady || !voiceReady || verifying || active || stopped) return;
        if (!video.videoWidth || !video.videoHeight) {
          retry("No live camera frame was available. Please try again.");
          return;
        }
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 512 / Math.max(video.videoWidth, video.videoHeight));
        canvas.width = Math.round(video.videoWidth * scale);
        canvas.height = Math.round(video.videoHeight * scale);
        canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
        const frame = canvas.toDataURL("image/jpeg", .9).split(",")[1];
        canvas.width = canvas.height = 0;
        verifying = true;
        clearTimeout(calibrationTimeout);
        document.getElementById("back").disabled = true;
        phase.textContent = "Face verification";
        setStatus("Matching your face with your registered profile…", true);
        verify(frame);
      };

      const runFaceCheck = () => {
        if ((!active && !starting) || stopped || video.readyState < 2 || video.currentTime === lastVideoTime) return;
        lastVideoTime = video.currentTime;
        const result = landmarker.detectForVideo(video, performance.now());
        const faces = result.faceLandmarks || [];
        const poseResult = poseLandmarker.detectForVideo(video, performance.now());
        const poses = poseResult.landmarks || [];
        // Setup frames and frames from a previous warning cannot count toward a new one.
        if (active && Date.now() >= nextWarningAt) {
          const item = checkObjects(video, performance.now());
          if (item === "phone") reportDisturbance("Possible phone in view", "Put phones away and check your camera preview.");
          else if (item) reportDisturbance(`${item} detected in the camera view`);
        }
        if (faces.length > 1) {
          if (!active && !verifying) setStatus("Only the registered student should be in view.");
          reportDisturbance("More than one face detected");
          return;
        }
        if (poses.length > 1) {
          reportDisturbance("Another person detected");
          return;
        }
        const pose = poses[0];
        const leftShoulder = pose?.[11];
        const rightShoulder = pose?.[12];
        const shouldersVisible = leftShoulder && rightShoulder
          && (leftShoulder.visibility ?? 0) > 0.45
          && (rightShoulder.visibility ?? 0) > 0.45;
        if (shouldersVisible) {
          const torsoX = (leftShoulder.x + rightShoulder.x) / 2;
          const torsoY = (leftShoulder.y + rightShoulder.y) / 2;
          if (baselineFrames < 20 && torsoBaselineSamples < 20) {
            referenceTorso.x = (referenceTorso.x ?? 0) + torsoX / 20;
            referenceTorso.y = (referenceTorso.y ?? 0) + torsoY / 20;
            torsoBaselineSamples++;
          } else if (active && referenceTorso.x !== null) {
            const shifted = Math.hypot(torsoX - referenceTorso.x, torsoY - referenceTorso.y) > 0.10;
            bodyMovementHits = shifted ? bodyMovementHits + 1 : Math.max(0, bodyMovementHits - 2);
            if (bodyMovementHits >= 10) {
              reportDisturbance("Sustained body movement detected");
              referenceTorso.x = torsoX;
              referenceTorso.y = torsoY;
              bodyMovementHits = 0;
            }
          }
        }
        if (faces.length === 0) {
          if (!active && !verifying && Date.now() - startTime > 2500) {
            setStatus("Center your face in the camera and look straight ahead.", true);
          }
          if (active && Date.now() - startTime > 1500) {
            missingFaceSince ??= Date.now();
            if (Date.now() - missingFaceSince > 800) {
              reportDisturbance("Face not visible in the camera");
            }
          }
          return;
        }
        missingFaceSince = null;

        const face = faces[0];
        const nose = face[1];
        const leftEye = face[33];
        const rightEye = face[263];
        const eyeWidth = leftEye && rightEye
          ? Math.hypot(rightEye.x - leftEye.x, rightEye.y - leftEye.y)
          : 0;
        if (eyeWidth < 0.001) return;
        const eyeCenterX = (leftEye.x + rightEye.x) / 2;
        const eyeCenterY = (leftEye.y + rightEye.y) / 2;
        // Normalize nose position by eye distance to estimate head turn
        // and looking down, independent of how close the student sits.
        const headYaw = (nose.x - eyeCenterX) / eyeWidth;
        const headPitch = (nose.y - eyeCenterY) / eyeWidth;
        const leftIris = face[468];
        const rightIris = face[473];
        const leftEyeInner = face[133];
        const rightEyeInner = face[362];
        let gazeX = null;
        if (leftIris && rightIris && leftEye && rightEye && leftEyeInner && rightEyeInner) {
          const leftEyeCenter = (leftEye.x + leftEyeInner.x) / 2;
          const rightEyeCenter = (rightEye.x + rightEyeInner.x) / 2;
          const leftRatio = (leftIris.x - leftEyeCenter) / Math.max(0.001, Math.abs(leftEye.x - leftEyeInner.x));
          const rightRatio = (rightIris.x - rightEyeCenter) / Math.max(0.001, Math.abs(rightEye.x - rightEyeInner.x));
          gazeX = (leftRatio + rightRatio) / 2;
        }
        if (baselineFrames < 20) {
          reference.yaw = (reference.yaw ?? 0) + headYaw / 20;
          reference.pitch = (reference.pitch ?? 0) + headPitch / 20;
          if (Number.isFinite(gazeX)) referenceGaze.x = (referenceGaze.x ?? 0) + gazeX / 20;
          baselineFrames++;
          if (baselineFrames === 20) {
            faceReady = true;
            activateWhenReady();
          }
          return;
        }

        // Small posture shifts are normal. Only a sustained turn away from
        // the screen or sustained downward look can trigger a warning.
        const lookingAway = Math.abs(headYaw - reference.yaw) > 0.22
          || Math.abs(headPitch - reference.pitch) > 0.30
          || (Number.isFinite(gazeX) && Number.isFinite(referenceGaze.x)
            && Math.abs(gazeX - referenceGaze.x) > 0.17);
        movementHits = lookingAway
          ? movementHits + 1
          : Math.max(0, movementHits - 2);
        if (movementHits >= 10) {
          reportDisturbance("Sustained head turn or looking away detected");
          // Recalibrate to the new neutral direction so a harmless glance
          // does not keep triggering warnings while the student faces still.
          reference.yaw = headYaw;
          reference.pitch = headPitch;
          if (Number.isFinite(gazeX)) referenceGaze.x = gazeX;
          movementHits = 0;
        } else if (!lookingAway) {
          // Follow tiny tracking drift without treating it as misconduct.
          reference.yaw = reference.yaw * 0.995 + headYaw * 0.005;
          reference.pitch = reference.pitch * 0.995 + headPitch * 0.005;
          if (Number.isFinite(gazeX)) referenceGaze.x = referenceGaze.x * 0.995 + gazeX * 0.005;
        }
      };

      motionTimer = setInterval(() => {
        try { runFaceCheck(); }
        catch (error) { cancel(`face tracking failed: ${error.message}`); }
      }, 120);

      recognizer = new SpeechRecognition();
      recognizer.continuous = true;
      recognizer.interimResults = true;
      recognizer.lang = navigator.language || "en-US";
      recognizer.onstart = () => {
        voiceReady = true;
        activateWhenReady();
      };
      recognizer.onresult = event => {
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const transcript = event.results[i][0]?.transcript?.trim() || "";
          const recognizedText = transcript.replace(/[^\p{L}\p{N}]/gu, "");
          // Interim transcripts arrive before a phrase is finalized, which
          // helps catch brief or quiet speech sooner. Ignore punctuation-only noise.
          if (recognizedText.length >= 3) {
            reportDisturbance("Speech detected");
            return;
          }
        }
      };
      recognizer.onerror = event => {
        if (["not-allowed", "service-not-allowed", "audio-capture"].includes(event.error)) {
          cancel("microphone or speech recognition permission failed");
        } else if (event.error === "network") {
          setStatus("Voice recognition briefly lost connection and is retrying. Keep the test open…", true);
        }
      };
      recognizer.onend = () => {
        if ((active || starting) && !stopped) {
          try { recognizer.start(); }
          catch (_) { cancel("speech recognition stopped"); }
        }
      };
      recognizer.start();
    } catch (error) {
      if (!stopped || !stream) retry(error.message || "Could not prepare your devices. Try again.");
    }
  });

  window.addEventListener("beforeunload", stop);
  return {
    stop, retry,
    activate() {
      if (!verifying || stopped || !parentDocument.fullscreenElement) return false;
      verifying = starting = false;
      active = true;
      return true;
    }
  };
}
