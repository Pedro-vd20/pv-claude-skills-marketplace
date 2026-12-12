# pv-claude-skills-marketplace

A personal library of coding skills and agents for [Claude Code](https://code.claude.com/docs), distributed as a Claude Code plugin marketplace.

## Using this marketplace

Add the marketplace (once):

```bash
claude plugin marketplace add Pedro-vd20/pv-claude-skills-marketplace
```

Install a plugin from it:

```bash
claude plugin install example-plugin@pv-claude-skills-marketplace
```

Both commands also work inside an interactive Claude Code session as slash commands:

```
/plugin marketplace add Pedro-vd20/pv-claude-skills-marketplace
/plugin install example-plugin@pv-claude-skills-marketplace
```

## Repo structure

```
.
├── .claude-plugin/
│   └── marketplace.json        # Marketplace manifest — lists every plugin below
└── plugins/
    └── example-plugin/         # One directory per plugin
        ├── .claude-plugin/
        │   └── plugin.json     # Plugin manifest (name, version, author)
        ├── skills/
        │   └── example-skill/
        │       └── SKILL.md    # One skill per directory
        └── agents/
            └── example-agent.md  # One agent per file
```

## Adding a new plugin

1. Create a new directory under `plugins/<plugin-name>/`.
2. Add `plugins/<plugin-name>/.claude-plugin/plugin.json` with at least `name` and `description`.
3. Add skills under `plugins/<plugin-name>/skills/<skill-name>/SKILL.md` and/or agents under `plugins/<plugin-name>/agents/<agent-name>.md`.
4. Register the plugin in `.claude-plugin/marketplace.json` by adding an entry to the `plugins` array with a `source` pointing at the new directory.
5. Commit and push.

## Adding a skill or agent to an existing plugin

- **Skill:** add a new folder under that plugin's `skills/` directory containing a `SKILL.md` with a `description` frontmatter field and the instructions in the body.
- **Agent:** add a new `.md` file under that plugin's `agents/` directory with `name` and `description` frontmatter and the system prompt in the body.

No marketplace.json change is needed for this case — only for adding a brand-new plugin.
