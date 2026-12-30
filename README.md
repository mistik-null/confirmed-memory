# Confirmed Memory

**Project memory for coding agents that saves only what you approve.**

An [agent skill](https://agentskills.io) with one small Python script. Tell your agent "remember that…" and it saves the fact. If the agent thinks something is worth keeping, it asks you first.

```text
> btw we never release on fridays here

Should I remember release days = never release on Fridays for this project?
```

- **You decide.** Guesses and passing remarks aren't saved without your yes.
- **One value per topic.** A correction replaces the old value. The agent is asked to check with you before saving a similar key.
- **Forgetting erases.** The value is removed from the store, and the history keeps no old values.
- **Per project or for all projects.** A project fact wins over a general one.
- **Local.** A SQLite file, Python's standard library, no network access and no account.

## Install

You need Python 3.9 or later. For Claude Code on Linux or macOS:

```bash
git clone https://github.com/mistik-null/confirmed-memory.git ~/.claude/skills/confirmed-memory
```

Start a new session and try:

```text
Remember that my test command is python -m unittest
```

Then close it, open it again and ask `What do you remember?`

For other agents that support skills, put this folder where that agent looks for them. So far I have tested it only in Claude Code on Linux.

## Where your facts are

| Facts | Folder |
|---|---|
| This project | `.confirmed-memory/` in the project, ignored by Git |
| All projects | `~/.confirmed-memory-user/` |

You can use the script without an agent:

```bash
python3 ~/.claude/skills/confirmed-memory/scripts/memory.py list
python3 ~/.claude/skills/confirmed-memory/scripts/memory.py forget "test command"
```

## Limits

- **The script can't prove that you said yes.** The skill tells the agent to ask, and that depends on the agent following its instructions.
- The agent reads your facts, so they go to whichever model provider it uses.
- The file isn't encrypted. The script refuses some obvious passwords and keys, but it can't recognize them all.
- Similar keys are found by comparing words. "Editor" and "favourite IDE" won't be matched.
- Forgetting can't remove a fact from earlier chats, backups or other files.
- Your agent may also have its own memory, which this skill doesn't control.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Where it comes from

This is based on Mnema Light, the memory in [Echo](https://github.com/mistik-null/echo-mistik), a small AI companion you can run yourself. For checking whether an AI's claims about the past are supported, see [Mistikguard](https://github.com/mistik-null/mistikguard).

[Apache License 2.0](LICENSE.txt) · © 2026 panosk
