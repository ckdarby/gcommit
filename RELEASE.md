# Release

Use this repeatable checklist to publish `ckdarby/gcommit`.

## Verify

```sh
python3 -m unittest discover
python3 -m compileall g gcommit tests
python3 -m pip install --require-hashes -r requirements-build.txt
rm -rf dist build gcommit.egg-info
python3 -m build --no-isolation
python3 -m twine check dist/*
python3 -m venv /tmp/gcommit-release
/tmp/gcommit-release/bin/python -m pip install --no-deps dist/*.whl
/tmp/gcommit-release/bin/gcommit --version
/tmp/gcommit-release/bin/gcommit doctor --help
```

## Publish

```sh
version="$(python3 -c 'import gcommit; print(gcommit.__version__)')"
git tag "v${version}"
git push origin "v${version}"
```

After publishing:

```sh
pipx install gcommit
gcommit doctor
```

## Roll Out

- 50 users: collect install failures and `gcommit doctor` output.
- 500 users: watch issue volume and model quality reports.
- Full release: watch issue volume, install success, and model quality reports.
