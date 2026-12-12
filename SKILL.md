---
name: work-map
description: Map a repository workflow from input to output using evidence from a pinned Git commit. Use for repository onboarding, for finding practices to apply in another project, or for seeing live agent activity on the files in a workflow.
---

# Work Map

## Start with this example

Run it in an empty folder.
It downloads work-map, maps how the bundled settings demo saves a theme, checks the map and opens the board.

```sh
git clone https://github.com/ds-package/work-map.git
MAP="$PWD/work-map/viewer/map.py"
REPO="$PWD/work-map"
JSON="$PWD/my-map.json"

cat > "$JSON" <<EOF
{
  "commit": "$(git -C "$REPO" rev-parse HEAD)",
  "question": "Where does a chosen theme get saved?",
  "view": "a6",
  "map": {
    "title": "Saving a theme",
    "intro": "The settings screen passes the chosen theme to one function, which shows it and stores it in the browser.",
    "columns": [
      ["input", "Choice", "The reader picks a theme"],
      ["stage", "Apply", "Show the theme and ask to save it"],
      ["output", "Saved theme", "The value kept in the browser"]
    ],
    "nodes": [
      ["ui", 0, 0, 0, "screen.js", "Listens for a theme change", "examples/preferences"],
      ["st", 0, 1, 0, "state.js", "Applies the theme and saves it", "examples/preferences"],
      ["db", 0, 2, 0, "storage.js", "Writes to localStorage", "examples/preferences"]
    ],
    "edges": ["ui>st:main", "st>db:main"]
  },
  "steps": [
    {"label": "ui", "lane": "Theme change", "file": "examples/preferences/screen.js", "line": 4},
    {"label": "ui>st", "lane": "Function call", "file": "examples/preferences/screen.js", "line": 5},
    {"label": "st>db", "lane": "Function call", "file": "examples/preferences/state.js", "line": 3},
    {"label": "db", "lane": "Browser storage", "file": "examples/preferences/storage.js", "line": 6}
  ]
}
EOF

python3 "$MAP" "$REPO" "$JSON" --ask
python3 "$MAP" "$REPO" "$JSON" --check-lines
python3 "$MAP" "$REPO" "$JSON" --static
```

`REPO` is the Git repository to map and `JSON` is the new map, saved outside that repository.
The last three commands check the evidence, check the layout (needs Node.js and Chrome) and serve the board.
Open the printed address, and stop the server with Ctrl-C.

To map your own project, set `REPO` to its absolute path and replace the JSON with what you find below.
The later sections use the same `MAP`, `REPO` and `JSON`; set them again in each new shell.

## Investigate

1. Identify the repository and the question from the request.
2. For a learning request, establish which practices interest the reader, such as design implementation or failure recovery.
3. Read the repository instructions, including relevant files under `docs/agents/` when present.
4. Locate candidate files with `rg --files`, excluding dependencies, generated output, secrets and restricted material.
5. Trace one representative path from its entry point through calls, state changes, persistence or response, and recovery.
6. Record the file and line that establish each connection at the chosen commit.
7. Mark which connections you observed at runtime.

At an HTTP boundary, cite the caller on the edge.
Cite the route registration on the receiving node when the handler is in scope.
For an external service, cite the local call on the external node and mark the service internals unverified.

## Build the board

Start from the example's JSON. `maps/self.json` in the work-map repository shows a larger board.

- Pin `commit` to the full 40-character hash of the revision you read (`git rev-parse HEAD`).
- Put the reader's question in `question` (up to 180 characters).
- Set `view` to `a6`.
- Name the selected flow in `map.title` (up to 64 characters).
- Explain how the flow works and why it matters in `map.intro` (up to 300 characters).
- Arrange `map.columns` in execution order with one input, zero to six stages and one output.
- Write each column as `[kind, name, description]` with an optional fourth field explaining the stage's contribution.
- Define each of the 1 to 40 nodes as `[id, order, column, 0, name, description, folder]`.
- Give each node a unique alphabetic ID of one to eight characters.
- Use zero-based column numbers and an order from 0 to 9 within each column.
- Keep filenames exact and descriptions within 64 characters.
- Connect existing IDs in `map.edges` with `a>b` or `a>b:main` for the primary flow. Every main edge needs its own evidence entry.
- Record 1 to 64 evidence entries in `steps` using `label`, `lane`, `file` and `line`.
- Use a node ID for evidence about a file's role or an edge label for evidence about a relationship.
- Describe the observed operation in `lane`, such as a file read or a function call.
- Cite a tracked UTF-8 source or document at a repository-relative path and a one-based line number.
- Inspect each cited line for credentials, personal paths and private text before including it.
- Keep each cited line within 500 characters and free of home paths (`~/`, `~name/`); public URLs may contain `~name`.
- For an alias import such as `from "~/lib"`, which is refused as a home path, cite the line that calls the imported function.
- For evidence in another repository, declare its pinned revision in `sources` and supply its local path through `--source`.

Explicit node evidence determines where file queries and live activity appear.
A file without node evidence belongs to the starting node of its first cited edge.

## Check before sharing

1. Query the board summary with `python3 "$MAP" "$REPO" "$JSON" --ask`.
2. Require exit status 0 and a first line beginning with `map:`.
3. If an `error:` line lists main edges, cite the line that makes each connection under the edge label, or drop `:main` when no line shows it. Only the summary `--ask` without a file path fails this way; a file query still exits 0.
4. Resolve every ID on a `missing` line by adding evidence for that secondary edge or node to `steps`.
5. Compare the input count, named stages and output count on the `flow:` line with the traced path.
6. Append a mapped file path after `--ask` to check its placement.
7. Verify that `at:` and the evidence lines identify the intended node and source.
8. Run `python3 "$MAP" "$REPO" "$JSON" --check-lines` with Node.js and Chrome available (`CHROME_BIN` can specify the browser path).
9. Require zero overlaps, text intersections and crowded parallel segments, with at most one crossing per edge on average.
10. If the check fails, inspect the affected edges with `--full` or save the measured layout with `--shot`.
11. Adjust the columns or folder groups until the layout passes.
12. Compare the main connections and reported directory paths against the pinned source.

The route in `viewer/preferences.json` traces how the application in `examples/preferences` saves a theme choice.
It has steps but no board columns.
With `--ask` it prints an `error:` line about the missing `map` and exits with status 0.

## Open the board

Start the server with `python3 "$MAP" "$REPO" "$JSON" --static` in a terminal that stays open after the task.

Use static mode for company or third-party repositories.
For a live activity request in your own workspace, omit `--static` to enable local session and Git activity.
Confirm that the printed loopback URL returns HTTP 200 before sharing it.
Select a file to inspect its evidence card and the cited line at the pinned revision.
In the universe view, focus the graph, move between dots with the arrow keys and press Enter to open the evidence card.
Stop the server with Ctrl-C when finished.

Live activity associates recent file actions with mapped nodes or their folder groups.
Shell edits and actions without a file path can be missing from the display.
An uncommitted change marker alone cannot identify its author.

## Report the result

Lead with the answer to the repository question.
Include the verified board URL and the flow it shows.
For onboarding, summarize the end-to-end path and the roles of the relevant directories.
For a learning request, give three to five practices supported by cited lines.
For each practice, identify a concrete application in the reader's repository if you inspected it.
For a live activity request, include the URL of the running live board.
List observed problems in the order they affect the workflow.
Distinguish code inspection from executed checks.
Identify unverified paths or external behavior explicitly.
