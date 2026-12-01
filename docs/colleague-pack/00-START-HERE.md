# SafeWorks — start here

This folder explains the SafeWorks project from the basics to the internals. It is written so that a person, or an AI assistant (Claude, ChatGPT, …) given these files, can understand and work on the project.

**Read in this order:**

| File | Level | What it answers |
|---|---|---|
| `01-BASICS.md` | Beginner | What SafeWorks is, who uses it, what a day with it looks like (a short story), the words used |
| `02-HOW-IT-IS-BUILT.md` | Intermediate | The parts, how they talk to each other, where the code lives, how it is hosted and tested |
| `03-ADVANCED.md` | Advanced | Offline sync, the workflow state machines, risk and due-date rules, security (anonymity, audit chain, MFA, signed links), languages, jobs, CI |
| `HANDOVER.md` | Reference | The complete project history, exact current state, logins, decisions, open items, how to continue in a new AI session |
| `API.md` | Reference | Every API route with its request/response shapes and rules |
| `DECISIONS.md` | Reference | Why each architectural choice was made |
| `VERIFY.md`, `CONTENT-REVIEW.md` | Reference | Legal/numeric values and library text that still need a qualified check |
| `HOSTING.md` | Reference | Production hosting plan (Lightsail Mumbai) and the Render test-server clock |
| `PROMPT-FOR-YOUR-AI.md` | Tool | A message to paste into Claude/ChatGPT together with these files |

**One-paragraph summary**

SafeWorks is two products in one public GitHub repository, https://github.com/Julyraj/safeworks-india. **SafeWorks India** is an offline safety library website/app for Indian workplaces: pick one of 23 industries, pick a task, and get the rules, procedure, live checklist, permit, toolbox talk and official documents for it. **SafeWorks Portal** is a multi-site safety observation system for one company: workers report hazards in 30 seconds from a phone or a QR code (offline too, anonymously if they want), the site safety officer rates each report on a 5×5 risk matrix and assigns actions, owners fix things and prove it with an after-photo, a different person verifies, inspections turn failed checklist items into actions, and everything is tracked, reminded, escalated and audited — in English, Hindi, Tamil and Kannada. The server is Python (FastAPI + PostgreSQL); the apps are React PWAs wrapped as Android APKs; a test server runs on Render; production is planned on AWS Lightsail Mumbai.

**Live test server:** https://safeworks-portal.onrender.com (field app `/`, admin console `/admin/`, library `/library/`, QR form `/q/<token>`). Free plan: sleeps after 15 min idle; its free database expires late November 2026 (see `HOSTING.md`). Demo logins are listed in `HANDOVER.md` §3; passwords are never written down anywhere.
