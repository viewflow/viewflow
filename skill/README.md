# Viewflow skill for AI coding assistants

`SKILL.md` teaches an AI coding assistant how to build with Viewflow. It loads
the Viewflow conventions and points to the full docs at
`https://docs.viewflow.io/llms-full.txt`.

## Install in Claude Code

Install it as a plugin, so it updates with Viewflow:

```
/plugin marketplace add viewflow/viewflow
/plugin install viewflow@viewflow
```

On Claude Code 2.1.275 or later, one line does both:

```
/plugin install viewflow --marketplace viewflow/viewflow
```

Or copy the skill file by hand:

```bash
mkdir -p ~/.claude/skills/building-with-viewflow
curl -fsSL https://raw.githubusercontent.com/viewflow/viewflow/main/skill/SKILL.md \
  -o ~/.claude/skills/building-with-viewflow/SKILL.md
```

To share it with your team, put it in the project instead:
`.claude/skills/building-with-viewflow/SKILL.md`.

## Install in the Claude app

Put `SKILL.md` in a folder named `building-with-viewflow`, zip the folder, and
upload the zip in the Skills section of Claude's settings.

## Other tools

For Cursor, Copilot, Codex, or similar, point the assistant at
`https://docs.viewflow.io/AGENTS.md`, or paste it into your project rules file.
