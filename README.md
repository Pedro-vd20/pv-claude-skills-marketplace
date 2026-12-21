# pv-claude-skills-marketplace

A personal library of coding skills and agents for [Claude Code](https://code.claude.com/docs), distributed as a Claude Code plugin marketplace.

## Using this marketplace

Add the marketplace (once):

```bash
claude plugin marketplace add Pedro-vd20/pv-claude-skills-marketplace
```

Install a plugin from it:

```bash
claude plugin install lang-style@pv-claude-skills-marketplace
```

Both commands also work inside an interactive Claude Code session as slash commands:

```
/plugin marketplace add Pedro-vd20/pv-claude-skills-marketplace
/plugin install lang-style@pv-claude-skills-marketplace
```

## Plugins

| Plugin | Status | Covers |
|---|---|---|
| `lang-style` | Built (python-style) | Per-language coding best practices and style guidelines |
| `testing-practices` | In progress (adversarial write-tests pipeline) | Testing rules; Opus-planned, Sonnet-written unit and integration tests for a change, touching only test files |
| `review-agents` | In progress (security review pipeline, readability, correctness, first-principles, and architecture reviewers) | Bug, test-coverage, style, security, and dependency review agents |
| `coding-workflows` | In progress (build-feature loop, first-principles skill, spec-to-techdoc agent) | Agent-loop workflows; spec-to-implementation-doc skills; first-principles decide/audit for design choices |
| `debugging-observability` | Planned | Root-cause debugging agents; logging/instrumentation and runbook skills |
| `skill-authoring` | Planned | Meta skills for authoring this marketplace's own skills/agents/CLAUDE.md/hooks |
| `git-workflows` | Planned | Git/worktree hygiene; PR and commit discipline |
| `codebase-docs` | Planned | Codebase comprehension/onboarding; docs-drift auditing; ADR writing |
| `ci-automation` | Planned | Headless/CI automation; model-routing and cost-control skills |

Each plugin is independently installable and versioned — install only what you need.

## Repo structure

```
.
├── .claude-plugin/
│   └── marketplace.json          # Marketplace manifest — lists every plugin below
└── plugins/
    └── <plugin-name>/            # One directory per plugin
        ├── .claude-plugin/
        │   └── plugin.json       # Plugin manifest (name, version, author)
        ├── skills/
        │   └── <skill-name>/
        │       └── SKILL.md      # One skill per directory
        └── agents/
            └── <agent-name>.md   # One agent per file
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
