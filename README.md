# work-map

work-map draws a repository as a left-to-right map of inputs, pipeline stages and outputs, where every point is tied to one file and line at a pinned commit.
Open it in your browser, click any point, and you read the exact line the map is based on.

![work-map drawing its own code: question and map, check evidence, serve locally, draw, map with evidence](docs/screenshot.png)

[한국어](README.ko.md)

## What it does

- **Shows the flow, not the folder tree.** Columns follow the real call order: what goes in, the stages in between, and what comes out.
- **Every point has evidence.** A map lists files and line numbers. work-map reads each line from one Git commit and refuses the map if a line is missing.
- **Shows what AI agents touch.** With the live view on, the board marks the files that local Claude Code or Codex sessions are reading and editing right now.

## Quick start

You need Python 3.9 or later and Git. No packages to install.

```sh
git clone https://github.com/ds-package/work-map.git && cd work-map
python3 viewer/map.py . maps/self.json
```

Open the local address printed in the terminal.
You get the map in the screenshot above: work-map, drawn from its own code.

Try a small app instead:

```sh
python3 viewer/map.py . viewer/preferences.json
```

This opens a settings demo. Change the theme, then follow where the value is saved and read back.
See [examples/preferences/README.md](examples/preferences/README.md) for the walkthrough.

## Map your own repository

A map is one JSON file. The shortest useful one looks like this:

```json
{
  "commit": "<40-character commit in the target repo>",
  "question": "Where does a saved theme go?",
  "steps": [
    {"label": "Save button", "lane": "UI", "file": "src/screen.js", "line": 2},
    {"label": "Write key", "lane": "Storage", "file": "src/storage.js", "line": 5}
  ]
}
```

Run it against the target repository:

```sh
python3 viewer/map.py path/to/repo path/to/map.json
```

For the full board, add `"view": "a6"` and a `map` with `columns`, `nodes` and `edges`.
[maps/self.json](maps/self.json) is a complete example.

Useful options:

| Option | What it does |
| --- | --- |
| `--static` | Opens without the live view. Reads no session logs. |
| `--ask` | Prints the map as text instead of opening a browser. Add a file path to see where that file sits. Exits 1 if a main edge has no evidence. |
| `--check-lines` | Counts overlapping and crossing lines in headless Chrome. Exits 1 if the board is hard to read. |
| `--source name=path` | Reads evidence from a second repository, for example `docs=../docs`. |

## What stays on your machine

- The only external request loads the GitHub profile image in the header. If it fails, the header shows the first letter of the owner’s name.
- The server listens on localhost and serves only the checked map. It never serves repository files by path.
- Evidence lines with home-directory paths or private keys are refused.
- The live view reads Claude Code and Codex session logs on your machine. It shows file paths and the kind of action (read, edit, command). It does not show prompts or tool output.
- If Orca is installed, the live view also shows Orca task titles and states. It does not show task descriptions or messages.
- Use `--static` for repositories you should not mix with local activity.

## Status

- The board, the universe view (files as a force graph by folder) and the live view work today.
- Some interface labels and error messages are still in Korean. English labels are planned.
- Tests: `cd viewer && python3 -m unittest`.
