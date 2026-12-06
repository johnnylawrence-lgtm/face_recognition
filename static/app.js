"use strict";
const API_BASE_URL = "https://face-recognition-w661.onrender.com";

/* ------------------------------------------------------------------ */
/* Elements & state                                                    */
/* ------------------------------------------------------------------ */

const screens = {
  home: document.getElementById("screen-home"),
  camera: document.getElementById("screen-camera"),
  result: document.getElementById("screen-result"),
};

const els = {
  startBtn: document.getElementById("start-btn"),
  systemStatus: document.getElementById("system-status"),
  statusIcon: document.getElementById("status-icon"),
  statusTitle: document.getElementById("status-title"),
  statusText: document.getElementById("status-text"),

  cameraFrame: document.getElementById("camera-frame"),
  video: document.getElementById("camera-video"),
  preview: document.getElementById("capture-preview"),
  cameraPlaceholder: document.getElementById("camera-placeholder"),
  cameraError: document.getElementById("camera-error"),
  cameraErrorText: document.getElementById("camera-error-text"),
  cameraRetryBtn: document.getElementById("camera-retry-btn"),
  cameraCancelBtn: document.getElementById("camera-cancel-btn"),
  cameraBackBtn: document.getElementById("camera-back-btn"),
  livePill: document.getElementById("live-pill"),
  captureBtn: document.getElementById("capture-btn"),
  captureLoading: document.getElementById("capture-loading"),
  loadingText: document.getElementById("loading-text"),
  cameraHint: document.getElementById("camera-hint"),
  canvas: document.getElementById("capture-canvas"),

  resultCard: document.getElementById("result-card"),
  resultIcon: document.getElementById("result-icon"),
  resultEyebrow: document.getElementById("result-eyebrow"),
  resultTitle: document.getElementById("result-title"),
  resultMessage: document.getElementById("result-message"),
  resultPreviewWrap: document.getElementById("result-preview-wrap"),
  resultPreview: document.getElementById("result-preview"),
  resultScore: document.getElementById("result-score"),
  retryBtn: document.getElementById("retry-btn"),
  homeBtn: document.getElementById("home-btn"),
};

const state = {
  stream: null,
  cameraReady: false,
  cameraSession: 0,
  checkSession: 0,
  busy: false,
  previewDataUrl: null,
  currentScreen: "home",
};

/* ------------------------------------------------------------------ */
/* Icons & copy                                                        */
/* ------------------------------------------------------------------ */

const ICONS = {
  success:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
  fail:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>',
  error:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></svg>',
  warning:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></svg>',
  check:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.4 2.4 4.6-4.8"/></svg>',
};

const REASON_MESSAGES = {
  matched:
    "Yuzingiz bazadagi ma'lumot bilan mos tushdi. Xush kelibsiz!",
  low_similarity:
    "Yuzingiz bazadagi rasmga mos kelmadi. Boshqa foydalanuvchi bilan urinib ko'ring yoki qayta rasmga oling.",
  no_face:
    "Rasmda yuz aniqlanmadi. Yuzingizni ramka ichiga joylashtirib, qayta urinib ko'ring.",
  multiple_faces:
    "Rasmda bir nechta yuz aniqlandi. Kadrda faqat bitta odam bo'lishi kerak.",
  invalid_face:
    "Yuzni tahlil qilib bo'lmadi. Kameraga to'g'ri qarab, qayta urinib ko'ring.",
  invalid_image:
    "Rasmni o'qib bo'lmadi. Qayta rasmga oling.",
};

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function showScreen(name, { focus = true } = {}) {
  Object.entries(screens).forEach(([key, element]) => {
    const active = key === name;
    element.hidden = !active;
    element.classList.toggle("is-active", active);
  });
  state.currentScreen = name;

  if (!focus) return;

  // Move focus to a sensible control without scrolling the page.
  requestAnimationFrame(() => {
    if (name === "home") els.startBtn.focus({ preventScroll: true });
    else if (name === "camera") els.cameraBackBtn.focus({ preventScroll: true });
    else els.retryBtn.focus({ preventScroll: true });
  });
}

function setStatus(type, title, text) {
  els.systemStatus.hidden = false;
  els.systemStatus.classList.toggle("is-ready", type === "ready");
  els.statusTitle.textContent = title;
  els.statusText.textContent = text;
  els.statusIcon.innerHTML = type === "ready" ? ICONS.check : ICONS.warning;
}

function cameraErrorMessage(error) {
  const name = error && error.name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Kameraga ruxsat berilmadi. Brauzer manzil qatoridagi kamera belgisini bosib, ruxsat bering.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "Kamera topilmadi. Qurilmaga kamera ulanganini tekshiring.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Kamera boshqa dasturda ishlatilmoqda. Uni yopib, qayta urinib ko'ring.";
  }
  if (name === "OverconstrainedError") {
    return "Kamera kerakli sozlamalarni qo'llab-quvvatlamadi. Qayta urinib ko'ring.";
  }
  if (name === "AbortError") {
    return "Kamera ishga tushirish to'xtatildi. Qayta urinib ko'ring.";
  }
  return "Kamerani ochib bo'lmadi. Ruxsatlarni tekshirib, qayta urinib ko'ring.";
}

function stopStreams() {
  state.cameraReady = false;
  if (state.stream) {
    state.stream.getTracks().forEach((track) => track.stop());
    state.stream = null;
  }
  if (els.video.srcObject) {
    els.video.srcObject = null;
  }
  els.video.pause?.();
  els.captureBtn.disabled = true;
  els.cameraFrame.classList.remove("is-live");
  els.cameraFrame.classList.remove("is-loading");
}

function stopCamera() {
  state.cameraSession += 1;
  stopStreams();
}

function waitForVideo(video) {
  return new Promise((resolve, reject) => {
    let timeoutId = null;

    const cleanup = () => {
      clearTimeout(timeoutId);
      video.removeEventListener("loadedmetadata", onReady);
      video.removeEventListener("canplay", onReady);
    };

    const onReady = () => {
      if (video.videoWidth > 0 && video.videoHeight > 0) {
        cleanup();
        resolve();
      }
    };

    if (video.readyState >= 2 && video.videoWidth > 0) {
      resolve();
      return;
    }

    timeoutId = setTimeout(() => {
      cleanup();
      reject(new Error("Kamera oqimi javob bermadi."));
    }, 10000);

    video.addEventListener("loadedmetadata", onReady);
    video.addEventListener("canplay", onReady);
  });
}

function resetCameraUI() {
  els.cameraFrame.classList.remove("is-live", "has-capture", "is-loading");
  els.cameraError.hidden = true;
  els.cameraErrorText.textContent = "";
  els.captureLoading.hidden = true;
  els.loadingText.textContent = "Rasm yuklanmoqda...";
  els.preview.hidden = true;
  els.preview.removeAttribute("src");
  els.video.hidden = false;
  els.cameraPlaceholder.hidden = false;
  els.livePill.hidden = false;
  const spinner = els.cameraPlaceholder.querySelector(".spinner");
  if (spinner) spinner.hidden = false;
  const placeholderText = els.cameraPlaceholder.querySelector("p");
  if (placeholderText) placeholderText.textContent = "Kamera ochilmoqda...";
  els.captureBtn.disabled = true;
  els.cameraHint.textContent =
    "Yaxshi yoritilgan joyda, kameraga to'g'ri qarang.";
}

function showCameraError(message) {
  stopStreams();
  els.livePill.hidden = true;
  els.cameraError.hidden = false;
  els.cameraErrorText.textContent = message;
  els.cameraHint.textContent =
    "Kamera ishlamasa, brauzer ruxsatlarini tekshiring yoki bosh ekranga qayting.";
  els.captureBtn.disabled = true;
  els.cameraFrame.classList.remove("is-live", "has-capture", "is-loading");
  els.captureLoading.hidden = true;
  els.cameraPlaceholder.hidden = false;
  const spinner = els.cameraPlaceholder.querySelector(".spinner");
  if (spinner) spinner.hidden = true;
  const placeholderText = els.cameraPlaceholder.querySelector("p");
  if (placeholderText) placeholderText.textContent = "Kamera ochilmadi";
  els.cameraRetryBtn.focus({ preventScroll: true });
}

async function requestJson(url, options = {}) {
  let response;
  try {
    const apiUrl = `${API_BASE_URL}${url}`;
    response = await fetch(apiUrl, { cache: "no-store", ...options });
  } catch {
    throw new ApiError(
      0,
      "Server bilan bog'lanishda xatolik. Internet aloqasini va FastAPI ishlayotganini tekshiring.",
    );
  }

  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!response.ok) {
    let detail = null;
    if (data) {
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail)) {
        detail = data.detail
          .map((item) => item && item.msg)
          .filter(Boolean)
          .join(", ");
      } else if (typeof data.message === "string") {
        detail = data.message;
      }
    }
    throw new ApiError(
      response.status,
      detail || `Server xatoligi (HTTP ${response.status}).`,
    );
  }

  if (data === null) {
    throw new ApiError(502, "Server bo'sh javob qaytardi.");
  }
  return data;
}

function canvasToBlob(canvas) {
  return new Promise((resolve) => {
    if (typeof canvas.toBlob === "function") {
      canvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.92);
      return;
    }
    resolve(null);
  });
}

/* ------------------------------------------------------------------ */
/* Camera flow                                                         */
/* ------------------------------------------------------------------ */

async function startCamera() {
  // Cancel any previous camera or in-flight check.
  state.checkSession += 1;
  state.busy = false;
  state.cameraSession += 1;
  const session = state.cameraSession;

  stopStreams();
  resetResult();
  resetCameraUI();
  showScreen("camera");

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showCameraError(
      "Brauzeringiz kamerani qo'llab-quvvatlamaydi yoki sahifa xavfsiz manzilda ochilmagan. http://127.0.0.1:8000 orqali ochib ko'ring.",
    );
    return;
  }

  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: "user",
        width: { ideal: 1280 },
        height: { ideal: 720 },
      },
      audio: false,
    });
  } catch (error) {
    if (
      error &&
      (error.name === "OverconstrainedError" ||
        error.name === "ConstraintNotSatisfiedError")
    ) {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: true,
          audio: false,
        });
      } catch (fallbackError) {
        if (session === state.cameraSession) {
          showCameraError(cameraErrorMessage(fallbackError));
        }
        return;
      }
    } else {
      if (session === state.cameraSession) {
        showCameraError(cameraErrorMessage(error));
      }
      return;
    }
  }

  if (session !== state.cameraSession) {
    stream.getTracks().forEach((track) => track.stop());
    return;
  }

  state.stream = stream;
  els.video.srcObject = stream;

  try {
    await waitForVideo(els.video);
    await els.video.play();
  } catch {
    if (session === state.cameraSession) {
      showCameraError(
        "Kamera oqimini ishga tushirib bo'lmadi. Kamerani yopib, qayta urinib ko'ring.",
      );
    }
    return;
  }

  if (session !== state.cameraSession) {
    stopStreams();
    return;
  }

  state.cameraReady = true;
  els.cameraFrame.classList.add("is-live");
  els.cameraPlaceholder.hidden = true;
  els.captureBtn.disabled = false;
  els.cameraHint.textContent =
    'Yuzingizni ramka ichiga joylashtiring va "Rasmga olish" tugmasini bosing.';
}

async function capturePhoto() {
  if (state.busy || !state.cameraReady || !state.stream) return;
  if (!els.video.videoWidth || !els.video.videoHeight) {
    showCameraError(
      "Kameradan rasm olish imkoni bo'lmadi. Kamerani qayta yoqing.",
    );
    return;
  }

  state.busy = true;
  const checkId = ++state.checkSession;
  els.captureBtn.disabled = true;
  els.cameraFrame.classList.add("is-loading");
  els.captureLoading.hidden = false;
  els.loadingText.textContent = "Rasm tayyorlanmoqda...";

  const video = els.video;
  const canvas = els.canvas;
  const maxWidth = 1280;
  const scale = Math.min(1, maxWidth / video.videoWidth);
  canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
  canvas.height = Math.max(1, Math.round(video.videoHeight * scale));

  const context = canvas.getContext("2d");
  if (!context) {
    stopStreams();
    showResultState({
      visualState: "error",
      title: "Tekshirib bo'lmadi",
      message: "Brauzer rasmni tayyorlay olmadi. Boshqa brauzerda urinib ko'ring.",
    });
    state.busy = false;
    return;
  }

  // Mirror the frame so the saved photo matches the selfie preview.
  context.save();
  context.translate(canvas.width, 0);
  context.scale(-1, 1);
  context.drawImage(video, 0, 0, canvas.width, canvas.height);
  context.restore();

  let dataUrl;
  try {
    dataUrl = canvas.toDataURL("image/jpeg", 0.9);
  } catch {
    stopStreams();
    showResultState({
      visualState: "error",
      title: "Tekshirib bo'lmadi",
      message: "Rasmni tayyorlab bo'lmadi. Qayta urinib ko'ring.",
    });
    state.busy = false;
    return;
  }

  state.previewDataUrl = dataUrl;
  els.preview.src = dataUrl;
  els.preview.hidden = false;
  els.cameraPlaceholder.hidden = true;
  els.cameraFrame.classList.add("has-capture");
  stopStreams();

  const blob = await canvasToBlob(canvas);
  if (checkId !== state.checkSession) return;
  if (!blob) {
    renderError(
      new ApiError(0, "Rasmni tayyorlab bo'lmadi. Qayta urinib ko'ring."),
    );
    return;
  }

  await uploadAndVerify(blob, checkId);
}

async function uploadAndVerify(blob, checkId) {
  try {
    els.loadingText.textContent = "Rasm yuklanmoqda...";
    const formData = new FormData();
    formData.append("file", blob, "capture.jpg");
    const upload = await requestJson("/api/upload", {
      method: "POST",
      body: formData,
    });

    if (checkId !== state.checkSession) return;
    if (!upload || typeof upload.image_url !== "string") {
      throw new ApiError(502, "Server rasm URL manzilini qaytarmadi.");
    }

    els.loadingText.textContent = "Yuz tekshirilmoqda...";
    const result = await requestJson("/api/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image_url: upload.image_url }),
    });

    if (checkId !== state.checkSession) return;
    renderResult(result);
  } catch (error) {
    if (checkId !== state.checkSession) return;
    console.error("Face verification failed:", error);
    renderError(error);
  } finally {
    if (checkId === state.checkSession) {
      state.busy = false;
      els.captureLoading.hidden = true;
      els.cameraFrame.classList.remove("is-loading");
    }
  }
}

/* ------------------------------------------------------------------ */
/* Results                                                             */
/* ------------------------------------------------------------------ */

function showResultState({
  visualState,
  eyebrow = "Tekshirish natijasi",
  title,
  message,
  score = null,
  retryLabel = "Qayta tekshirish",
}) {
  els.resultCard.className = `result-card is-${visualState}`;
  els.resultIcon.innerHTML = ICONS[visualState] || ICONS.error;
  els.resultEyebrow.textContent = eyebrow;
  els.resultTitle.textContent = title;
  els.resultMessage.textContent = message;

  if (state.previewDataUrl) {
    els.resultPreview.src = state.previewDataUrl;
    els.resultPreviewWrap.hidden = false;
  } else {
    els.resultPreview.removeAttribute("src");
    els.resultPreviewWrap.hidden = true;
  }

  if (typeof score === "number" && Number.isFinite(score)) {
    els.resultScore.textContent = `O'xshashlik darajasi: ${(score * 100).toFixed(1)}%`;
    els.resultScore.hidden = false;
  } else {
    els.resultScore.textContent = "";
    els.resultScore.hidden = true;
  }

  els.retryBtn.textContent = retryLabel;
  els.captureLoading.hidden = true;
  els.cameraFrame.classList.remove("is-loading");
  showScreen("result");
}

function renderResult(result) {
  // The backend's `success` flag is the authoritative 0.85 threshold decision.
  const matched = Boolean(result && (result.success ?? result.match));
  const reason = result && result.reason;

  if (matched) {
    showResultState({
      visualState: "success",
      title: "Mos tushdi",
      message: REASON_MESSAGES.matched,
      score: result.score,
    });
    return;
  }

  const message =
    REASON_MESSAGES[reason] ||
    "Yuzingiz bazadagi rasmga mos kelmadi. Qayta urinib ko'ring.";
  const score = reason === "low_similarity" ? result.score : null;

  showResultState({
    visualState: "fail",
    title: "Mos tushmadi",
    message,
    score,
  });
}

function renderError(error) {
  const message =
    error instanceof ApiError
      ? error.message
      : "Kutilmagan xatolik yuz berdi. Qayta urinib ko'ring.";
  showResultState({
    visualState: "error",
    eyebrow: "Xatolik",
    title: "Tekshirib bo'lmadi",
    message,
    retryLabel: "Qayta urinish",
  });
}

function resetResult() {
  state.previewDataUrl = null;
  els.resultCard.className = "result-card";
  els.resultIcon.innerHTML = "";
  els.resultEyebrow.textContent = "Tekshirish natijasi";
  els.resultTitle.textContent = "Tekshirish natijasi";
  els.resultMessage.textContent = "";
  els.resultPreview.removeAttribute("src");
  els.resultPreviewWrap.hidden = true;
  els.resultScore.textContent = "";
  els.resultScore.hidden = true;
  els.retryBtn.textContent = "Qayta tekshirish";
}

/* ------------------------------------------------------------------ */
/* Health & navigation                                                 */
/* ------------------------------------------------------------------ */

async function loadHealth() {
  try {
    const health = await requestJson("/api/health");
    const issues = [];
    const faceEngine = health.face_engine || {};

    if (!health.storage || !health.storage.configured) {
      issues.push(
        "Supabase Storage sozlanmagan. .env faylida SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_BUCKET va SUPABASE_REFERENCE_BUCKET ni to'ldiring.",
      );
    }
    if (!faceEngine.ready) {
      issues.push(
        faceEngine.error
          ? `Yuz modeli: ${faceEngine.error}`
          : "Yuz modeli yuklanmagan.",
      );
    } else if (!faceEngine.reference_faces) {
      issues.push(
        faceEngine.reference_error ||
          "face-images bucket'ida namuna rasm topilmadi. Supabase Storage'ga reference rasm yuklang.",
      );
    }

    if (issues.length) {
      setStatus("warning", "Sozlamalar to'liq emas", issues.join("\n"));
    } else {
      setStatus(
        "ready",
        "Tizim tayyor",
        `${faceEngine.reference_faces} ta namuna rasm yuklangan. Tekshirishni boshlashingiz mumkin.`,
      );
    }
  } catch {
    setStatus(
      "warning",
      "Server holati noma'lum",
      "FastAPI server ishlayotganini tekshiring. Sahifa ochilgan bo'lsa ham /api/health javob bermadi.",
    );
  }
}

function goHome() {
  state.checkSession += 1;
  state.busy = false;
  stopCamera();
  resetCameraUI();
  resetResult();
  showScreen("home");
  loadHealth();
}

/* ------------------------------------------------------------------ */
/* Events                                                              */
/* ------------------------------------------------------------------ */

els.startBtn.addEventListener("click", () => {
  startCamera();
});

els.captureBtn.addEventListener("click", () => {
  capturePhoto();
});

els.cameraRetryBtn.addEventListener("click", () => {
  startCamera();
});

els.cameraBackBtn.addEventListener("click", goHome);
els.cameraCancelBtn.addEventListener("click", goHome);
els.homeBtn.addEventListener("click", goHome);

els.retryBtn.addEventListener("click", () => {
  startCamera();
});

window.addEventListener("pagehide", () => {
  state.checkSession += 1;
  stopCamera();
});

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */

resetCameraUI();
showScreen("home", { focus: false });
loadHealth();
