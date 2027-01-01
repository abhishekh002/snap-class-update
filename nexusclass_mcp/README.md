# Nexusclass study tools

## In AI Learning Studio

Select **MCP** beside the study mode. **MCP on** confirms that the local
tools are active. New chats keep your selected tool and start with an empty
history. When you reopen an existing chat, it uses its own last selection.
Choose **Study notes** or **Quiz**,
then paste text or attach a readable document and send. **Reuse text** fills
the box with the last pasted lesson. For **Study plan**, enter topics separated
by commas and choose the number of days and minutes per day.

In **Study notes**, try “What is Python?” for a short explanation or “How do I
learn Python?” for a beginner guide. Both work without an online tutor and
include a runnable example and a Word download. If the tool has no built-in
answer, choose **Ask online tutor** to send just the question and continue
chatting online. To extract notes instead, paste lesson content or choose
**Attach a lesson**. Attachments stay on the Nexusclass server in MCP mode.

Select **MCP on** to return to the online tutor. Leaving local tools detaches
the current file. MCP messages stay out of the online tutor's history. These
tools process the lesson on the computer hosting Streamlit. Students need
only the site in a browser. The standalone menu runs on your own computer.

## Hosting AI Studio on Streamlit Community Cloud

1. Publish the reviewed MCP changes to the branch connected to the app.
   For this project, check that the Cloud dashboard points to
   `abhishekh002/snap-class-update`, branch `main`, entry file `app.py`.
2. Keep the existing app settings and secrets. **No MCP key, URL or port is
   needed.** Root `requirements.txt` includes `nexusclass_mcp/requirements.txt`
   with `mcp==1.30.0`. Keep both files. Use Python 3.12 for a fresh
   deployment. The SDK requires 3.10+ and the project's exam launcher uses
   Python 3.11+ features. Keep an existing compatible runtime.
   Check the build log for the interpreter and dependency install.
3. Once the app reloads, use a test account. Turn on MCP, choose Study notes
   and paste two definitions on separate lines. Check the source lines. Run
   Quiz on the same text and check its answer key. Run Study plan on
   `Motion, Energy` for two days at 30 minutes per day. Expect 60 minutes.
   Repeat from a second browser session with different text. Check that
   each session shows only its own results. Use synthetic material for testing.

### How the hosted process works

Studio launches one child per tool call. Built-in guides can answer directly.
The child runs the same Python executable as Streamlit with
`-I -B -X utf8` and an absolute script path. The working directory is the
server folder. The script adds the checkout root explicitly. Isolated Python
ignores `PYTHONPATH` and user-site installs, so install packages into the
app environment. No Windows launcher, writable checkout, bytecode cache,
external API or separate web service is required by the study tools.
The server disables the SDK's automatic dotenv lookup.

- Studio allows 10 study requests per rolling minute per Streamlit session,
  including retries. A new chat keeps the limit. Reconnecting with a new
  session resets it. Only timestamps are stored for this limit.
- At most two children run concurrently per Streamlit process. Extra requests
  get a busy message and can be retried. These limits are local to the process.
- Cold starts include imports and the MCP handshake. After a 30-second
  deadline the SDK closes the pipes and stops an unresponsive child.
  Cleanup can take a few extra seconds. Retry once with a shorter lesson.
- The tools process at most 30,000 characters per lesson. Oversized input
  is rejected before launch. The child discards diagnostics and Studio shows
  fixed error messages. Keep protocol traces and request-body logging off.

See [Cloud app updates](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/edit-your-app)
and [Python isolated mode](https://docs.python.org/3/using/cmdline.html#cmdoption-I).

## Standalone menu

Double-click **Study.cmd** on this Windows computer. The local client starts the
MCP server, shows a menu and stops the server on exit. The three tools run
offline. They need no account, subscription or API key.

## Try a lesson

1. Enter **1** and press Enter again to use the sample physics lesson. To use
   your own material, paste the text and type `/end` on a separate line.
2. Enter **2** to take a quiz on that material. Answer with a letter for a
   multiple-choice question or type the missing word for a blank. Repeat to shuffle.
3. Enter **3** for a plan. Try `Motion, Forces, Energy`, then enter the number of
   days and minutes per day.
4. Enter **4** to replace the text or **0** to exit.

Notes are selected sentences with references to the original lines. Quizzes
work best with one definition per line, such as `Velocity is the rate of change
of displacement.` The tools return fewer questions when there is little material.
No model writes new explanations or checks whether the supplied facts are correct.

## Connect another MCP client

Choose a **local stdio** server. Use the absolute path to
`nexusclass_mcp\.venv\Scripts\python.exe` as the command. Pass `-I`, `-B`,
`-X`, `utf8` and the absolute path to `nexusclass_mcp\server.py` separately.
The default stdio transport opens no listening port.

For example, in PowerShell from the project root, this optional command registers
the server with Codex for your user account.

```powershell
$python = (Resolve-Path .\nexusclass_mcp\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\nexusclass_mcp\server.py).Path
codex mcp add nexusclass -- $python -I -B -X utf8 $server
```

To undo that registration, run `codex mcp remove nexusclass`. The local menu
works independently of Codex. Other clients may send text to their own AI
services and have separate usage costs. Use the menu for offline study.

| Tool | Inputs | Result |
| --- | --- | --- |
| `make_study_notes` | `text`, optional `max_points` (1–20) | Key terms and source lines |
| `create_quiz` | `text`, optional `count` (1–20) and `seed` | Questions, options and a separate answer key |
| `create_study_plan` | `topics` (1–40), optional `days` (1–60) and `minutes_per_day` (10–240) | Daily study, review and practice blocks |

Pass up to 30,000 characters of text. The tools have no access to attendance,
grades, saved class files or student profiles. The client holds your lesson in
memory until you exit. The optional `studio_lesson` prompt reuses the app's
Notes, Practice or Plan instructions and leaves generation to the connected client.

## Download a study result

In AI Learning Studio, choose **Download** below an MCP result. Save a Word
document for notes, a quiz or a study plan. Quiz answers are excluded unless
you select **Include answer key**. You can upload the file to your own Drive.

For a plan, choose the first day and start time in India time, then select
**Download calendar file**. Import the .ics file in your calendar app. Each
day has its own topics and activities. Import once to avoid duplicates.

No account connection is required. The app prepares the selected result in
memory and sends it to your browser only when you download it.

## Setup on another Windows computer

Keep this folder inside the Nexusclass source tree because the server imports
the existing Studio prompt and document length limit. From the project root,
use Python 3.12 or newer. Only the installation step needs an internet connection.

```powershell
python -m venv .\nexusclass_mcp\.venv
& .\nexusclass_mcp\.venv\Scripts\python.exe -m pip install -r .\nexusclass_mcp\requirements.txt
& .\nexusclass_mcp\.venv\Scripts\python.exe -I -B -m unittest discover -s nexusclass_mcp -v
```

## Optional private Streamable HTTP endpoint

Skip this section for the hosted student app. This endpoint is for trusted
server clients that can supply a static bearer header. Studio always uses
stdio. The endpoint has no OAuth discovery, student accounts or per-user
permissions. Never put the token in frontend code, URLs or chat.

1. Use a separate always-on Linux VM with Python 3.12, a dedicated unprivileged
   service account, a DNS name and an HTTPS reverse proxy. One vCPU and 1 GB
   RAM is a starting estimate for light use. Keep port 8000 private. Restrict
   access to trusted clients at the firewall or proxy.
2. Copy only `nexusclass_mcp/{server.py,study.py,http_transport.py,limits.py,requirements.txt}`,
   `src/__init__.py` and `src/ai/{__init__.py,studio.py,document_reader.py}`
   under `/opt/nexusclass`, preserving directories. Install as the deployment
   user and keep the source and environment read-only for the service account.

   ```sh
   cd /opt/nexusclass
   python3.12 -m venv /opt/nexusclass/venv
   /opt/nexusclass/venv/bin/python -m pip install -r nexusclass_mcp/requirements.txt
   ```

3. Generate 32 random bytes with a password manager and use unpadded URL-safe
   Base64. In the service manager's secret settings inject the value as
   `NEXUSCLASS_MCP_TOKEN`. Startup requires 32–256 letters, digits, underscores
   or hyphens. Configure a single process with restart on failure and this
   start command. Without the transport option the server uses stdio.

   ```sh
   /opt/nexusclass/venv/bin/python -I -B -X utf8 /opt/nexusclass/nexusclass_mcp/server.py --transport streamable-http
   ```

4. Expose only HTTPS at your own domain. Keep the SDK host check enabled
   by setting the upstream Host header to the loopback address. For example,
   replace the hostname in this [Caddy configuration](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).
   Keep header and body logging disabled.

   ```caddyfile
   mcp.example.org {
       reverse_proxy /mcp 127.0.0.1:8000 {
           header_up Host 127.0.0.1:8000
       }
   }
   ```

5. Check that a POST without credentials returns 401 before connecting any
   client. Use a private [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
   client with the URL `https://mcp.example.org/mcp` and a securely supplied
   `Authorization` header using the Bearer scheme. Initialize, list the three
   tools and call one with synthetic text. Rotate the secret and restart if
   exposed. To disable the endpoint, remove the proxy route and stop the service.

This stateless endpoint handles POST with JSON responses. It rejects Origin
headers and query strings. It limits bodies to 256 KiB, applies a 15-second
async request deadline and allows 60 HTTP requests per rolling minute across
the process, including handshake and failed requests. A 429 response includes
`Retry-After`. This is a shared limit, so keep the endpoint private.

### Verification scope

Windows checks with Python 3.14.6 covered stdio with a clean environment and
unrelated working directory, Unicode, stalled child cleanup, Studio limits,
in-memory HTTP guards and all three tools over loopback HTTP. In a separate
simulation, two concurrent children processed distinct synthetic lessons with
file writes and external connections blocked. A third request received a busy
message and succeeded on retry. Linux hosting, proxy/TLS setup and real
classroom load still need deployment checks.
