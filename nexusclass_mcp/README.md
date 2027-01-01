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
tools run on the computer hosting Streamlit. A hosted copy would process the
lesson on that host. The standalone menu below runs on your own computer.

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
`nexusclass_mcp\.venv\Scripts\python.exe` as the command. Pass `-I`, `-B`
and the absolute path to `nexusclass_mcp\server.py` as three separate arguments.
The client launches it on demand. There is no web address or listening port.

For example, in PowerShell from the project root, this optional command registers
the server with Codex for your user account.

```powershell
$python = (Resolve-Path .\nexusclass_mcp\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\nexusclass_mcp\server.py).Path
codex mcp add nexusclass -- $python -I -B $server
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
