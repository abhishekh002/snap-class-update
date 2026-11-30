# ExamSpace

ExamSpace is a mobile-responsive, single-page HTML/CSS/JavaScript test app. Supabase stores tests and submissions so a teacher's share link works on other devices.

## 1. Install the database schema

In the Supabase SQL editor, run [`../supabase/migrations/202611300002_exam_platform.sql`](../supabase/migrations/202611300002_exam_platform.sql). This creates the test tables, public safe-view/begin/submit functions, teacher-only result policies, and the profile table. Students only receive question text, options, and marks from the public test function; the answer key stays in the database and MCQs are graded there.

## 2. Connect the app

The browser needs the Supabase project URL and **public anon key**. Never use a service-role key here.

- If the app is served by `scripts/run_exam_platform.py`, it reads `supabase_url` and `supabase_key` from `.streamlit/secrets.toml`, or `SUPABASE_URL` and `SUPABASE_ANON_KEY` from the environment.
- On static hosting, enter the URL and anon key in the first-run setup screen. They are stored in that browser's local storage. For a hosted deployment, you can inject `window.EXAM_SUPABASE_CONFIG = {url: "…", anonKey: "…"}` before the app script so students do not need to configure each device.

## 3. Create the first teacher

Create an account from ExamSpace. New accounts deliberately receive Student role so visitors cannot grant themselves teacher access. In Supabase SQL editor, approve a teacher by email:

```sql
update public.exam_profiles
set role = 'teacher'
where lower(email) = lower('teacher@example.com');
```

Then sign in again. Teacher access is checked by database row-level security, not a browser-only role flag.

## Run locally

From the project root:

```powershell
.venv\Scripts\python.exe scripts\run_exam_platform.py
```

Open [http://localhost:8090](http://localhost:8090). The local server serves `/test/<uuid>` as the app page, so copied share links resolve correctly. Camera and microphone access are allowed on localhost. To use the app from phones or other devices, deploy it to an HTTPS static host; a plain LAN HTTP server is not a secure context for camera access.

## Deploy

Publish the contents of `exam-platform/` to an HTTPS static host. The included `_redirects` file rewrites `/test/<uuid>` paths to `index.html`; Netlify-compatible hosts use it directly. On other hosts, add the equivalent single-page-app rewrite. Configure the Supabase URL and anon key as described above, and add the deployment URL to Supabase Auth's allowed redirect URLs.

## What it does

- Teachers create tests with title, description, MCQ questions, four options, answer key, marks, local start/deadline date and time pickers, and a duration.
- Each test receives a unique `/test/<uuid>` share link. The page shows start/deadline in the viewer's local timezone and a live countdown.
- Students provide a name and email, allow camera and microphone, then enter full screen before questions appear. Three recorded violations auto-submit the attempt. Re-entry into full screen requires a user click because browsers restrict fullscreen to user gestures.
- One attempt per normalized email is enforced by a unique database key. Submission and MCQ scoring are performed by a database function.
- Teachers see status and submissions and can export CSV. A light/dark theme toggle is included.

Browser fullscreen and focus checks discourage ordinary tab switching; browsers cannot prevent OS-level switching or tampering with developer tools. The stored violation count comes from the browser client and should be treated as an exam signal rather than tamper-proof evidence.
