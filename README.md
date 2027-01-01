# projectstatus

Measures a code project from the terminal: how big it is, which parts are complicated, what imports what, which code was copied, and whether a password slipped in.

![The overview and the most complex functions of a project](docs/terminal.svg)

## Install

You need Python 3.9 or newer.

```bash
pip install git+https://github.com/Luppole/projectstatus.git
```

Then go to any project and run `projectstatus`.

## Commands

| Command | What it shows |
| --- | --- |
| `projectstatus` | Languages, tests, commits and the files that matter most |
| `projectstatus files --sort lines` | Every file, by its number of lines |
| `projectstatus tree --depth 2` | The folders, with the lines of code in each |
| `projectstatus complexity` | Python functions, most complex first |
| `projectstatus issues` | Python code worth a second look, and what to do about it |
| `projectstatus copies` | Blocks of code that appear more than once, in any language |
| `projectstatus docs` | How much of the public Python code has docstrings |
| `projectstatus imports` | Which Python files the others depend on, and circular imports |
| `projectstatus secrets` | Passwords, tokens and key files that should not be there |
| `projectstatus git` | People, commits for each week and the files that change most |
| `projectstatus search "TODO" -i` | Lines that match a regular expression |
| `projectstatus snapshot` | Remembers today's size |
| `projectstatus history` | How the project grew between snapshots |
| `projectstatus timeline` | How the project grew, measured from its git history |
| `projectstatus compare main` | What your branch changed: size, files, complexity and new secrets |
| `projectstatus report -o report.html` | A report in `.html`, `.md`, `.json` or `.csv`, or an `.svg` badge |
| `projectstatus check` | Fails when code is too complex or has secrets, for CI |
| `projectstatus menu` | All of this from a list, without typing commands |

Every command takes `--path` for another folder, `--exclude` to skip files or folders by name, and `--top` for the number of rows.

## What did my branch change?

`projectstatus compare main` measures both sides and shows the difference. It starts where your branch left `main`, so what others merged since then doesn't count as yours.

![Comparing a branch with main](docs/compare.svg)

## Reports

The HTML report is one file with no outside links, so you can mail it or keep it with a release.

![The HTML report](docs/report.png)

## In CI

```yaml
- run: pip install git+https://github.com/Luppole/projectstatus.git
- run: projectstatus check --max-complexity 15
```

In an older project, `projectstatus check --since main` only fails on code that your branch made worse, so you don't have to clean up everything first. The checkout step then needs `fetch-depth: 0`, to have the history.

This repository checks itself the same way.

## How it counts

- `timeline` and `compare` read old versions straight from git. Nothing in your folder is touched.
- In a git repository it reads the files git knows, so `.gitignore` is respected. Folders such as `node_modules` and `dist` are always skipped.
- A line with any code on it counts as code. Docstrings count as comments.
- Complexity is the number of paths through a function: one, plus one for each `if`, loop, `and`, `or`, `except` and so on. Above 10 is marked.
- Copies must be at least 8 lines. Spacing and blank lines don't matter.
- The search for secrets knows the key formats of AWS, GitHub, Google, Slack and Stripe, and also looks for random-looking values given to names like `password`. It only ever prints the first four characters.

Complexity, issues, docs and imports work for Python. Everything else works for the 30 or so languages in [`languages.py`](src/projectstatus/languages.py).

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

MIT licensed. See [LICENSE](LICENSE).
