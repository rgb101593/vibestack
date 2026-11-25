# Vibestack

Five published instruction pages. All five matched their approved text. Two of them still sent people to the previous inbox. A record from the running job showed where the reports actually went. The old inbox would have had a very peaceful afternoon.

A corrected draft already existed. The main agent checked it, then opened both published pages to verify the fix. The full version is in [the inbox story](example.md).

Vibestack is a private preview for people who ship things with coding agents. One agent stays responsible for what really happened. It can hand a task to a second agent you choose, and it still owns the outcome. It reads the documentation your project already uses and checks the result before calling anything finished.

## Give it an errand

The working integration today is the Codex pilot. Adapters for other harnesses are future work. Start with [setup](docs/setup.md), then try this in your main chat.

```text
/vibeon errand Fix the broken link in the help page and check it opens.
```

Plain `/vibeon` starts planning. `/vibeoff` stops. The tests run with `python3 -B -m unittest discover -s tests`.

If it surprised you, good or bad, tell us what happened. The weird cases teach us the most.
