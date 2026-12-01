# Prompt to paste into Claude / ChatGPT (attach the files in this folder)

```
I am joining a project called SafeWorks (public repo: https://github.com/Julyraj/safeworks-india).
I have attached its documentation pack. Please:

1. Read 00-START-HERE.md, then 01-BASICS.md, 02-HOW-IT-IS-BUILT.md, 03-ADVANCED.md, and use HANDOVER.md,
   API.md, DECISIONS.md, VERIFY.md, CONTENT-REVIEW.md and HOSTING.md as reference.
2. Explain the project to me in three levels: (a) what it is and who uses it, in plain words with the story from
   01-BASICS.md; (b) how it is built and how a report travels from a phone to "Closed"; (c) the advanced internals
   (offline sync commands, state machines, risk/due-date rules, anonymity, audit hash chain, MFA, signed links).
3. Then list: the current state (what is live, what is Phase 2), the open decisions in HANDOVER.md section 5,
   and the exact commands to run it locally (HANDOVER.md sections 7–8).
4. Answer my follow-up questions from these files first; if something is not in them, say so and point me to the
   file or folder in the repo where the answer would be (02-HOW-IT-IS-BUILT.md section 2.5 maps topics to code).
Do not invent passwords, keys or legal values; the docs deliberately leave them out or mark them "verify".
```

Tips
- The whole pack is also in the repository at `docs/colleague-pack/`, so an AI that can read GitHub can fetch it directly.
- If your assistant can run code, `02-HOW-IT-IS-BUILT.md` §2.7 gets a local copy running with demo data in a few minutes.
- `HANDOVER.md` §6 has a ready-made first message for a Claude *coding* session that will continue the work.
