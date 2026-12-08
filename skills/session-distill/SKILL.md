---
name: session-distill
description: >-
  End-of-session distillation playbook. Use when wrapping up a coding session or
  when the user asks to save what was learned today into the Second Brain.
---

# Session Distillation Playbook

When concluding a meaningful coding or debugging session:

1. **Review what actually mattered**:
   - Did we make an architectural or tooling decision? -> `decision`
   - Did we solve a tricky bug or environment issue? -> `bugfix`
   - Did the user state a lasting preference? -> `preference`
   - Did we establish a reusable pattern? -> `pattern`
2. **Check for duplicates first**:
   - Call `recall(...)` to see if an older memory already exists on this topic.
   - If an older decision changed, use `supersede_memory(old_id, ...)`.
3. **Keep each memory atomic**:
   - One topic per note, clear `summary` (1-2 sentences), structured `content`, `tags`, 5-8 multilingual `keywords` (English + the user's language if non-English), and `links` to related memory IDs if known.
4. **Skip noise**:
   - Do not save routine file edits, temporary typos, or raw chat transcripts.
5. **Pattern → Skill Promotion (User-Approved Only)**:
   - If 3 or more recurring `pattern` memories accumulate around the same workflow (e.g., deployment checklist, review standards, migration steps), suggest consolidating them into a reusable `skills/<topic>/SKILL.md` playbook.
   - Wait for explicit user approval before creating a new skill file. Never auto-promote `bugfix`, `decision`, or `note` entries into skills (keep those in `vault/` so the skill list stays lean).
