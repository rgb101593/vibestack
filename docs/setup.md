# Try the Codex pilot

Start in a disposable Git working copy with an initial commit, macOS or Linux, Python 3 and a Codex Main chat for that folder. Run the following in a terminal from the Vibestack checkout. Open a Main chat in the test project and ask it to return its own chat ID from the host or by running `printenv CODEX_THREAD_ID` in that chat’s command environment. Paste the ID it reports in place of `YOUR_MAIN_CHAT_ID` below. A separate terminal can lack that variable. Replace `/path/to/test-project` with the absolute path to your disposable repository.

```sh
python3 -B skills/vibeon/scripts/vibestack.py install --project /path/to/test-project --main-thread YOUR_MAIN_CHAT_ID
python3 -B skills/vibeon/scripts/vibestack.py status --project /path/to/test-project --session YOUR_MAIN_CHAT_ID
```

Installation registers the skill in that project and leaves the chat in off mode. For native prompt and recovery handling, install the two optional project hooks. Use the same absolute path for both arguments when Main runs from the project root.

```sh
python3 -B skills/vibeon/scripts/activation.py install --project /path/to/test-project --from-cwd /path/to/test-project
python3 -B skills/vibeon/scripts/recovery.py install --project /path/to/test-project
```

Review the hooks in the host and enable the ones you trust. Reload the host if it has cached its skill list. The native skill invocation is `$vibeon`. The project prompt router also recognizes `/vibeon` as literal chat text.

For a first test, use a disposable project whose help page contains a broken local link with a known destination. In its registered Main chat, send `$vibeon Fix the broken link on the help page and check that it opens.` Expect one corrected link, an actual destination check and a return to planning.

In Main, enter `/vibeon` to plan a task. On first use Main asks for any missing documentation destination. You can work without a second chat. When an assignment benefits from a worker, use the [routing guide](../skills/vibeon/references/routing.md) to check the current model profile, host support and permissions. Only an explicit request can create a dedicated executor. Use `/vibeon` followed by a clear instruction to execute it. The legacy `errand` and `project` aliases follow the same rules. Enter `/vibeoff` to stop. If a hook or executor is unavailable, Main should say which step still needs attention.

## Check or upgrade a pilot

Run these commands from the current Vibestack checkout for each previously installed working copy. An upgrade swaps the owned skill link and receipt. It leaves chats, pairings, work, hooks and release approvals alone. A new checkout needs its own enrollment.

```sh
python3 -B skills/vibeon/scripts/vibestack.py upgrade --project /path/to/test-project
python3 -B skills/vibeon/scripts/workflow.py health --project /path/to/test-project --session YOUR_MAIN_CHAT_ID --probe
```

The probe writes a temporary file in coordination storage and closes it immediately. Run without `--probe` for a permissions check. Use `--release DIGEST` to compare with a specific release. An active Main should reload the installed skill, inspect its saved task and acknowledge the release on its next turn. A successful upgrade does not prove that a running chat has read the new instructions.

The first successful task update converts the old ledger under the project lock. Upgrade linked copies together before new task writes. Use `workflow.py read` to export the logical record. Legacy helpers refuse the new index. After conversion, use an index-aware release for recovery. Restoring an earlier helper alone cannot restore the old format, and large exports can exceed the old limits.

## Remove the pilot

To remove the installation, remove any hooks you installed in reverse order, then remove the skill. It preserves the project's local task records. An existing pilot can keep using its installed version during migration. Setting up a second background cleanup or publication service is separate from installing the skill.

```sh
python3 -B skills/vibeon/scripts/recovery.py remove --project /path/to/test-project
python3 -B skills/vibeon/scripts/activation.py remove --project /path/to/test-project --from-cwd /path/to/test-project
python3 -B skills/vibeon/scripts/vibestack.py uninstall --project /path/to/test-project
```

See the [skill](../skills/vibeon/SKILL.md) for command behavior and the [project notes](../vault/INDEX.md) for scope and verification.
