<div align="center">

**English** · [简体中文](./README.zh-CN.md)

<img src="frontend/public/deskpilot.svg" width="86" height="86" alt="DeskPilot lobster logo" />

# DeskPilot · Control your Mac from your phone

**Pick a movie trailer on your phone and watch it on your Mac. Start a Tencent Meeting with one tap.**

<p>
  <img src="https://img.shields.io/badge/status-in%20development-C73E20" alt="In development" />
  <img src="https://img.shields.io/badge/macOS-15.2%2B-143833" alt="macOS 15.2+" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-009688" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-16-111111" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/React-19-087EA4" alt="React 19" />
</p>

[Demo](#demo) · [Architecture](#architecture) · [Quick start](#start) · [Extend DeskPilot](#extend)

</div>

> [!NOTE]
> **DeskPilot is a personal project in progress. It currently supports video playback and Tencent Meeting.**
> If you want to pause a video, adjust the volume, or control another app, you can [add those actions yourself](#extend).

Connect your iPhone and Mac to the same Wi-Fi network, then scan a QR code to pair them. Your Mac runs the local server and performs the actions. Safari on your phone shows progress and results. **You can use the manual controls without an AI API key or a cloud server.**

The current interface is in Simplified Chinese. This guide pairs English explanations with the Chinese labels you'll see on screen.

<a id="demo"></a>
## 🎬 Demo

![The phone requests a video while the Mac dashboard shows task counts, a chart lookup failure, and a successful retry](media/demo.gif)

*The phone view is on the left and the Mac dashboard is on the right. The recording and screenshots use an isolated test setup with sample data and simulated video and meeting actions.*

<table>
<tr>
<th width="33%">Phone remote</th>
<th width="33%">Pick one of three movies</th>
<th width="33%">Confirm before joining</th>
</tr>
<tr>
<td><img src="media/remote.png" alt="Command field, shortcuts, and the most recent task on the phone" width="100%"></td>
<td><img src="media/movies.png" alt="Three movie titles and release years, awaiting a selection" width="100%"></td>
<td><img src="media/join.png" alt="Meeting confirmation screen with the meeting number masked and options to join or cancel" width="100%"></td>
</tr>
</table>

## ✨ What you can do

| Task | On your phone | On your Mac |
| --- | --- | --- |
| Play a video | Tap **直接点播**, enter a movie title, then choose a trailer, behind-the-scenes footage, or a clip. | DeskPilot searches Bilibili in a separate Chrome window and checks that the video itself has started playing. |
| Browse popular movies | Tap **热门选片** or **看看热门电影** and pick one of three titles. | DeskPilot fetches titles and release years from Maoyan's all-time Chinese box office chart. Playback waits for your choice. |
| Try a different video | Tap **换一个** under the playback result. | DeskPilot skips the last video and looks for another match for the same movie. |
| Join a meeting | Enter a 9- or 10-digit meeting ID, check the last four digits, then tap **确认加入**. | The native helper checks the join form, microphone, and camera before attempting to join. Sign in or enter a password on the Mac if prompted. |
| Start a meeting | Tap the orange **一键开会** button. | DeskPilot opens Tencent Meeting or brings it to the front, then tries to click **快速会议** (Quick Meeting) once. It doesn't invite anyone or send the meeting ID back to the phone. |

> [!IMPORTANT]
> **The one-tap button acts immediately.** Leave the Mac's mouse and keyboard alone for a few seconds. The message **已点击快速会议** confirms the click only. Check the Mac to see whether the meeting actually started. Starting a meeting by text command still requires confirmation.

### Optional text commands

With DeepSeek configured, you can send the following Chinese commands from the home screen. Tapping an example fills the input field so you can edit it before sending.

| Example to enter | Meaning |
| --- | --- |
| 播放《流浪地球 2》的预告片 | Play the trailer for *The Wandering Earth 2*. |
| 找一部热门电影播放 | Find a popular movie and let me choose. |
| 帮我加入腾讯会议 | Join a Tencent Meeting. Add your meeting ID after the phrase. |
| 帮我创建一个腾讯会议 | Start a Tencent Meeting for me. |

### Mac dashboard

Approve or revoke a pairing and review today's activity on the Mac. Expand a reason under **未成功与取消** (Unsuccessful and canceled tasks) to see the steps leading up to it and how to recover. The phone shows up to seven days of tasks for the current pairing. Refreshing the page never resubmits a command.

![Mac dashboard with four video requests, two verified plays, one failed lookup, and one pending selection](media/dashboard.png)

In this example, two of four requests succeeded, one failed, and one is waiting for a movie selection. Three requests have finished, so the verified success rate is **2 ÷ 3 ≈ 66.7%**. The dashboard counts Quick Meeting clicks separately. Median completion time includes only successful tasks whose results reached the phone.

<a id="architecture"></a>
## 🧩 Architecture

![The phone and dashboard connect to FastAPI over HTTPS. The Mac checks permissions, runs actions, and stores results. An optional cloud model interprets redacted text.](media/architecture-en.svg)

1. **Pair devices.** The Mac serves the app over HTTPS. The phone submits a pairing code. Compare the device IDs on both screens before approving the request on the Mac.
2. **Interpret commands.** Manual controls go directly to the relevant workflow. For text commands, the Mac validates and redacts the input before sending it to the optional model. The model has no permission to click desktop controls.
3. **Run actions.** Playwright controls Chrome for video playback. Native macOS helpers handle Tencent Meeting. The phone polls for updates and retrieves the original task when it reconnects.
4. **Keep results.** SQLite stores pairing state, tasks, and event timelines locally. The dashboard shows aggregate metrics and redacted failure reasons.

| Component | Technology | Source |
| --- | --- | --- |
| Phone and desktop UI | Next.js 16, React 19, TypeScript, Tailwind CSS | [Remote and pairing](frontend/app/page.tsx) · [Dashboard](frontend/app/dashboard.tsx) |
| Local server | Python 3.12, FastAPI, Pydantic | [Routes and task scheduling](backend/app/main.py) |
| Video search | Playwright, Chrome, Maoyan charts | [Selection and retries](backend/app/films.py) · [Player](backend/app/player.py) |
| Meeting controls | Objective-C, Accessibility, ScreenCaptureKit, Vision | [Join](backend/app/meeting.py) · [Start](backend/app/creation.py) · [Window recognition](scripts/vision-create.m) |
| Storage and metrics | SQLite, SQLAlchemy, Alembic | [Storage](backend/app/storage.py) · [Statistics](backend/app/statistics.py) |
| Text commands | Optional DeepSeek API | [Intent recognition and validation](backend/app/intent.py) |

<a id="start"></a>
## 🚀 Quick start

### 1. Prepare your Mac

- Connect your Mac and iPhone to the same trusted Wi-Fi network. We recommend macOS 15.2 or later.
- Install Git, [uv](https://docs.astral.sh/uv/), [Node.js 24](https://nodejs.org/), npm, and Google Chrome. The commands below use uv to set up Python 3.12.
- For meetings, install Tencent Meeting for Mac and the Xcode Command Line Tools. You can skip the meeting helpers if you only want video playback.

### 2. Install and start DeskPilot

Run these commands in Terminal on the Mac. Build the frontend before starting the server for the first time. FastAPI serves the generated files from `frontend/dist`.

```bash
git clone https://github.com/DylanMak-T/DeskPilot.git
cd DeskPilot
(cd backend && uv venv --python 3.12 && uv pip install -r requirements.txt)
(cd frontend && npm ci && npm run build)
bash 启动.command
```

Keep Terminal open. A separate Chrome window should show **扫码配对** (Scan to pair). The default Mac-only address is `https://127.0.0.1:8443/`. **On your phone, use the network address in the QR code.** For later launches, double-click `启动.command` in Finder. Press Control+C in the original Terminal window to stop the server.

### 3. Pair your iPhone

1. Open the project's `data` folder in Finder. AirDrop **only** `DeskPilot.cer` to your own iPhone. Keep the private key, database, and the rest of the folder on the Mac.
2. On the iPhone, go to **Settings → General → VPN & Device Management**. Inspect the downloaded profile. Verify that it came from your Mac and compare the certificate's entire SHA-256 fingerprint with the one in Terminal before installing it.
3. Go to **Settings → General → About → Certificate Trust Settings**. Enable full trust only for the certificate you verified. If Safari shows a security warning, stop and check the address and certificate.
4. Scan the QR code with the iPhone camera. In Safari, enter the six-digit code shown on the Mac and tap **请求配对** (Request pairing). If both screens show the same device ID, click **允许配对** (Allow pairing) on the Mac.

The pairing code changes every three minutes. A pairing session lasts up to seven days. If the network changes or the certificate expires, you may need to verify a new certificate. When you stop using DeskPilot, revoke the pairing on the Mac and remove the certificate's trust and profile on the phone.

### 4. Play your first video

Tap **直接点播** (Play by title), enter `蜡笔小新` (*Crayon Shin-chan*), choose **预告片** (Trailer), and tap **在 Mac 上播放** (Play on Mac). Check the title and playback progress in the new Chrome window. Handle any ads, sign-in prompts, or CAPTCHAs on the Mac.

## 🎥 Set up Tencent Meeting

Install Tencent Meeting at `/Applications/TencentMeeting.app` and sign in on the Mac. If needed, run `xcode-select --install` to install the command line tools. Run the command for each feature you want from the repository root, then review the macOS permission prompts.

| Feature | Command | macOS permissions |
| --- | --- | --- |
| Join a meeting | `bash scripts/build-join.sh --request` | Accessibility |
| Start a meeting with one tap | `bash scripts/build-vision.sh --request` | Accessibility, Screen & System Audio Recording |

- **Joining a meeting.** Open the blank **加入会议** (Join Meeting) form on the Mac. Turn off the microphone and camera. Check the last four digits on your phone before confirming. To try the form without joining, tap **取消** (Cancel).
- **Starting a meeting.** Stay signed in and check your audio and video settings first. The helper inspects the Tencent Meeting window locally as needed and does not capture audio. For an extra confirmation step, choose **开会选项** (Meeting options) → **查看开会请求** (Review request).
- **Managing permissions.** You can revoke helper permissions under **System Settings → Privacy & Security**. Rebuilding a helper may require granting access again. Client updates, dialogs, overlapping windows, and connectivity can affect automation.

## ⚙️ Optional configuration

To enable text commands, stop the server and run the following from the repository root. The copy command preserves an existing configuration file.

```bash
cp -n backend/.env.example backend/.env
open -e backend/.env
```

Set `DEEPSEEK_API_KEY` locally, save the file, and restart DeskPilot. Keep keys out of frontend code, commits, and screenshots.

| Variable | Purpose |
| --- | --- |
| `DEEPSEEK_API_KEY` | Leave blank to use the manual controls. When configured, the model can receive redacted commands. |
| `MODEL_NAME`, `MODEL_BASE` | Model name and API endpoint. See the [example configuration](backend/.env.example) for defaults. |
| `MODEL_TIMEOUT`, `MODEL_MAX_TOKENS` | Request timeout and maximum output length. |
| `LAN_IP`, `PORT` | Set these in the launch environment to override automatic LAN address selection and the default port of 8443. |

Model calls incur charges. DeskPilot estimates usage against a monthly budget of **CNY 30** for this app. The provider determines the actual bill. Video searches send search terms to the video platform. Charts, video playback, Tencent Meeting, and cloud model calls require internet access. Keep the local service off the public internet.

## 🧪 Run the tests

After building the frontend, run these commands from the repository root.

```bash
(cd backend && .venv/bin/python -m pytest -q)
(cd frontend && npm test -- --run && npm run lint && npx tsc --noEmit)
backend/.venv/bin/python scripts/preview-join.py --desktop
```

The last command uses a temporary database and isolated browser sessions to test pairing, retries, statistics, and revocation. It simulates video playback and meeting actions. Git ignores the screenshots it writes to `docs/evidence/`.

**Tested on an iPhone and Mac** — playback by title, refreshing without replaying, canceling a meeting request, and bringing Tencent Meeting to the front to open Quick Meeting.

**Still to verify** — joining a live meeting, playing and switching videos from the popular movie list on real devices, and starting Tencent Meeting when the app is fully closed. DeskPilot currently has no Windows client and does not support control from outside the local network, arbitrary system commands, or automatic invitations.

<a id="extend"></a>
## 🛠️ Extend DeskPilot

A pause and resume button would make a good first addition. This feature is still open for implementation.

1. Add an action to the [player](backend/app/player.py) that controls only the video window DeskPilot opened. Return a clear message if no video is active.
2. Check device authorization in the [backend routes](backend/app/main.py). Define the action and response, reusing task deduplication and error handling.
3. Validate the response in the [API client](frontend/app/remote.ts), then add a button to the [phone remote](frontend/app/page.tsx).
4. Cover unpaired devices, repeated taps, failures, and recovery in the [backend tests](backend/tests/test_app.py) and [frontend tests](frontend/app/remote.test.ts). Check the result in an isolated browser.

See the [developer guide and API reference (Chinese)](docs/development.md) for more details. Have an idea for your own setup? [Open an issue](https://github.com/DylanMak-T/DeskPilot/issues) describing what you'd like to control. Please leave out pairing codes, meeting IDs, and personal screenshots.
