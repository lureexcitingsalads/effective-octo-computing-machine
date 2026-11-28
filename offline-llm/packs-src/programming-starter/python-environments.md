# Python Virtual Environments

## Why use one
A virtual environment is a self-contained directory with its own Python interpreter and installed packages. It keeps each project's dependencies separate, so upgrading a library for one project cannot break another.

## Creating and activating
Create one with `python3 -m venv .venv` inside the project folder. Activate it on Linux or macOS with `source .venv/bin/activate`, or on Windows with `.venv\Scripts\activate`. While active, `pip install` puts packages inside `.venv`. Run `deactivate` to leave it.

## Recording dependencies
`pip freeze > requirements.txt` records the exact installed versions. On another machine, `pip install -r requirements.txt` recreates the same set. Do not commit the `.venv` folder itself to git; add it to `.gitignore`.
