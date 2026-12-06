# FaceCheck

A simple face-verification web app built with **HTML, CSS, JavaScript, FastAPI,
OpenCV, and Supabase Storage**.

The browser opens the camera, captures a photo, sends it to the FastAPI backend,
the backend uploads it to Supabase Storage, and then downloads it again and checks
it with OpenCV against reference faces stored in a separate Supabase Storage
bucket. The result is displayed as **"Mos tushdi"** or **"Mos tushmadi"**.

## Features

- One-page UI with three screens: home, camera, result.
- Camera capture with clear permission/device/error messages.
- Server-side Supabase upload — credentials never reach the browser.
- Reference faces are downloaded from Supabase Storage at startup; no local
  reference-image folder is required.
- OpenCV **YuNet** face detector + **SFace** face recognizer.
- Stays on the result screen; no automatic redirect.
- "Bosh ekranga qaytish" returns manually and the app can run unlimited checks
  without a page reload.
- Health check with configuration warnings on the home screen.
- Size, MIME-signature, and URL allow-list validation on the backend.

## Flow

```text
Home
  └─ "Login tekshirish"
       └─ Camera + "Rasmga olish"
            └─ POST /api/upload  ──►  Supabase Storage
                 └─ signed image URL
                      └─ POST /api/verify { image_url }
                           └─ backend downloads the image
                                └─ OpenCV: detect + compare faces
                                     └─ Result screen
                                          ├─ "Mos tushdi"
                                          ├─ "Mos tushmadi"
                                          └─ "Qayta tekshirish" / "Bosh ekranga qaytish"
```

The result screen never redirects by itself. The camera is stopped after the
capture, and a new check starts only when the user presses a button.

## Project structure

```text
face_recognition/
├── app/
│   ├── config.py          # .env settings
│   ├── matching_config.py # face-matching threshold (0.85 = 850/1000)
│   ├── face_engine.py     # OpenCV YuNet + SFace pipeline
│   ├── storage.py         # Supabase upload, signed URL, safe download
│   └── main.py            # FastAPI routes and static serving
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js             # Camera, upload, verify, screen state
├── models/
│   ├── face_detection_yunet_2023mar.onnx
│   └── face_recognition_sface_2021dec.onnx
├── .env.example
├── requirements.txt
├── run.py
└── README.md
```

## Requirements

- Python 3.10+ (tested on Python 3.14)
- A Supabase project with two Storage buckets (captured images + reference faces)
- A camera and a modern browser (Chrome, Edge, Firefox, Safari)
- Camera access requires a secure context: `localhost`, `127.0.0.1`, or HTTPS.
  Opening `static/index.html` directly with `file://` will not work.

## Quick start

### 1. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Create the Supabase Storage buckets

Create two buckets in your Supabase project:

1. `face-checks` — stores captured photos while they are verified.
2. `face-images` — stores the reference photos used for recognition.

In the dashboard go to **Storage** → **New bucket** for each one. Keep both
buckets **private**. The backend accesses them with the service role key, and it
creates short-lived signed URLs for captured images, so public buckets are not
necessary.

You can use different bucket names by setting `SUPABASE_BUCKET` and
`SUPABASE_REFERENCE_BUCKET` in `.env`.

### 3. Configure environment variables

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```dotenv
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-service-role-or-secret-key
SUPABASE_BUCKET=face-checks
SUPABASE_REFERENCE_BUCKET=face-images
```

Where to find the values:

- **SUPABASE_URL**: Supabase dashboard → **Project Settings** → **API** →
  **Project URL**.
- **SUPABASE_SERVICE_ROLE_KEY**: the `service_role` key (or the new secret key
  beginning with `sb_secret_`) from the same page. This key bypasses RLS; keep it
  on the server only.

`SUPABASE_KEY` is also accepted as an alias for `SUPABASE_SERVICE_ROLE_KEY`.

### 4. Upload reference faces to Supabase Storage

Upload the photo(s) of the person who should pass the check to the
`face-images` bucket. The bucket may contain files at its root or group them
into folders:

```text
face-images/
├── authorized/
│   ├── face.jpg
│   └── face-2.jpg
└── another-person/
    └── photo.jpg
```

Supported formats are JPG, JPEG, PNG, WebP, and BMP. Use one clear,
front-facing face per image. Two to five varied photos per person give better
results.

The backend downloads these images with the Supabase service role key when
FastAPI starts; no local copy is needed. Restart the server after adding,
removing, or replacing reference photos. If the bucket is empty or cannot be
read, the app still starts but reports a configuration warning and verification
returns a clear error.

### 5. Run the app

```powershell
python run.py
```

Or without the reloader:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in the browser.

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `SUPABASE_URL` | yes | — | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | yes | — | Supabase service role / secret key |
| `SUPABASE_BUCKET` | no | `face-checks` | Bucket for captured images |
| `SUPABASE_REFERENCE_BUCKET` | no | `face-images` | Bucket containing reference faces |
| `SUPABASE_SIGNED_URL_EXPIRES` | no | `600` | Signed URL lifetime in seconds (60–3600) |
| `FACE_MATCH_THRESHOLD` | no | `0.85` | SFace cosine similarity threshold (0.85 = 850/1000) |
| `FACE_DETECT_THRESHOLD` | no | `0.80` | YuNet detection confidence threshold |
| `MAX_UPLOAD_MB` | no | `10` | Max upload/download size (1–50 MB) |

The match threshold is **`0.85` (850/1000)** and is stored separately in
`app/matching_config.py`. A similarity score greater than or equal to `0.85`
returns `success: true` and the UI shows **"Mos tushdi"**. A lower score returns
`success: false` and the UI shows **"Mos tushmadi"**.

The value can still be overridden with `FACE_MATCH_THRESHOLD` in `.env`. Lower it
slightly if genuine users are often rejected; raise it for stricter matching.

## How recognition works

1. At startup, FastAPI downloads the reference photos from the Supabase
   `face-images` bucket and builds an SFace embedding for each one.
2. The browser captures a JPEG and sends it to `POST /api/upload`.
3. FastAPI verifies the file signature and size, then uploads it to Supabase
   Storage using the service role key.
4. The backend creates a short-lived signed URL and returns it to the browser.
5. The browser sends that URL to `POST /api/verify`.
6. The backend refuses URLs that do not point to its own Supabase host and
   bucket, downloads the image, and checks the size/MIME type again.
7. OpenCV **YuNet** detects faces. Exactly one face is required.
8. OpenCV **SFace** extracts a 128-dimensional feature vector for the face.
9. Cosine similarity is computed against every downloaded reference embedding.
   The best score is compared with `FACE_MATCH_THRESHOLD`.
10. The API returns `{success, match, reason, score, threshold, ...}`. The UI
    uses `success` to show **"Mos tushdi"** or **"Mos tushmadi"**.

Possible `reason` values:

| Reason | Meaning |
| --- | --- |
| `matched` | Similarity is at or above the threshold |
| `low_similarity` | A face was found, but it does not match |
| `no_face` | No face was detected |
| `multiple_faces` | More than one face was detected |
| `invalid_face` | The face could not be aligned/encoded |
| `invalid_image` | The downloaded file is not a readable image |

## API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Frontend |
| `GET` | `/api/health` | Engine, model, reference-face, and Supabase status |
| `POST` | `/api/upload` | `multipart/form-data` field `file`; uploads to Supabase |
| `POST` | `/api/verify` | JSON `{"image_url": "..."}`; runs the face check |
| `GET` | `/api/docs` | Interactive Swagger UI |

Example verification response:

```json
{
  "success": false,
  "match": false,
  "reason": "low_similarity",
  "score": 0.1345,
  "threshold": 0.85,
  "face_count": 1
}
```

`success` is `true` only when the best SFace similarity is at least the
configured threshold (`0.85` by default). `match` is kept as a backwards-compatible
alias with the same value.

## Security notes

- Supabase credentials are read from `.env` on the backend only. The frontend
  contains no Supabase URL or keys.
- `.env` is ignored by Git.
- Both Storage buckets should stay private. Reference photos are downloaded
  with the service role key; captured photos are exposed only through
  short-lived signed URLs.
- Uploaded images are stored under `checks/YYYY/MM/DD/` in the bucket.
  Configure a Supabase lifecycle/retention policy if you do not want to keep
  them. For production use, consider deleting the object after verification.
- The verify endpoint only accepts URLs on the configured Supabase host and
  bucket, preventing the backend from being used as a general URL fetcher.
- Upload/download size limits and file-signature checks are enforced.
- There is no authentication or rate limiting in this demo. Add auth, CSRF
  protection, and rate limiting before exposing it publicly.
- There is no liveness/anti-spoofing check. A printed photo or a photo on a
  screen could pass. Add liveness detection for a production login system.
- The service role key bypasses Supabase RLS. Never put it in frontend code or
  commit it.

## Models

The models in `models/` come from [OpenCV Zoo](https://github.com/opencv/opencv_zoo):

- `face_detection_yunet_2023mar.onnx` — YuNet face detector
- `face_recognition_sface_2021dec.onnx` — SFace face recognizer (~37 MB)

See the model folders in OpenCV Zoo for their licenses and citations.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Home shows "Supabase Storage sozlanmagan" | Copy `.env.example` to `.env`, fill in the values, restart the server |
| Home says no reference images found | Upload at least one face photo to the `face-images` bucket and restart |
| Reference bucket cannot be listed/downloaded | Check `SUPABASE_REFERENCE_BUCKET`, the bucket's private access policies, and the service role key |
| "Kameraga ruxsat berilmadi" | Allow camera access in the browser's site settings |
| "Kamera topilmadi" | Connect/enable a camera and close apps that may be using it |
| Camera works on the PC but not on a phone | Use HTTPS or `localhost`; plain LAN IPs are not secure contexts |
| Always "Mos tushmadi" | Replace/add reference photos; use good lighting; adjust `FACE_MATCH_THRESHOLD` |
| "Yuz aniqlanmadi" | Move closer, improve lighting, keep the face inside the oval guide |
| "Rasmni Supabase Storage'ga yuklab bo'lmadi" | Check the bucket name, project URL, and service role key |
| "Rasm URL manzili ruxsat etilmagan" | `SUPABASE_URL` does not match the URL returned by Supabase |
| `face-images bucket'ida ... topilmadi` | Upload at least one reference photo to the bucket and restart |
| OpenCV warning about "Targets are not supported" | Harmless backend warning |

## Notes

- The frontend is plain HTML/CSS/JavaScript; no React, Django, or build step.
- The backend serves the frontend and API from the same origin, so no CORS
  configuration is required.
- The app supports repeated checks without reloading the page.
