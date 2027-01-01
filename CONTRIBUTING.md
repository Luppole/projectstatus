# Contributing

1. Fork the repository and make a branch.
2. Run `pip install -e ".[dev]"`.
3. Make your change, with a test for it.
4. Run `pytest`, `ruff check .` and `projectstatus check`. CI runs the same three.
5. Open a pull request that says what changed and why.

To add a language, add one line to `src/projectstatus/languages.py`. To add a command, write a function in `cli.py` and put it in `COMMANDS`; its docstring becomes the help text.

Found a bug? Open an issue with the command you ran and what it printed.
