---
name: work-map
description: Map a repository workflow from input to output using evidence from a pinned Git commit. Use for repository onboarding, for finding practices to apply in another project, or for seeing live agent activity on the files in a workflow.
---

# Work Map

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

Use `maps/self.json` as the board template.
Run the commands below from the public repository root.
For another project, replace the first positional argument with its Git root and the second with its map JSON path.

- Pin `commit` to the full 40-character hash of the revision you read.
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
- Connect existing IDs in `map.edges` with `a>b` or `a>b:main` for the primary flow.
- Record 1 to 64 evidence entries in `steps` using `label`, `lane`, `file` and `line`.
- Use a node ID for evidence about a file's role or an edge label for evidence about a relationship.
- Describe the observed operation in `lane`, such as a file read or a function call.
- Cite a tracked UTF-8 source or document at a repository-relative path and a one-based line number.
- Inspect each cited line for credentials, personal paths and private text before including it.
- For evidence in another repository, declare its pinned revision in `sources` and supply its local path through `--source`.

Explicit node evidence determines where file queries and live activity appear.
A file without node evidence belongs to the starting node of its first cited edge.

## Check before sharing

1. Query the board summary.

   ```sh
   python3 viewer/map.py . maps/self.json --ask
   ```

2. Require exit status 0 and a first line beginning with `map:`.
3. Compare the input count, named stages and output count on the `flow:` line with the traced path.
4. Append a mapped file path after `--ask` to check its placement.
5. Verify that `at:` and the evidence lines identify the intended node and source.
6. Run the layout check with Node.js and Chrome available (`CHROME_BIN` can specify the browser path).

   ```sh
   python3 viewer/map.py . maps/self.json --check-lines
   ```

7. Require zero overlaps, text intersections and crowded parallel segments, with at most one crossing per edge on average.
8. If the check fails, inspect the affected edges with `--full` or save the measured layout with `--shot`.
9. Adjust the columns or folder groups until the layout passes.
10. Compare the main connections and reported directory paths against the pinned source.

The route in `viewer/preferences.json` traces how the application in `examples/preferences` saves a theme choice.
It has steps but no board columns.
The following diagnostic prints an `error:` line about the missing `map` and exits with status 0.

```sh
python3 viewer/map.py . viewer/preferences.json --ask
```

## Open the board

Start the server in a terminal that stays open after the task.

```sh
python3 viewer/map.py . maps/self.json --static
```

Use static mode for company or third-party repositories.
For a live activity request in your own workspace, omit `--static` to enable local session and Git activity.
Confirm that the printed loopback URL returns HTTP 200 before sharing it.
Select a file to inspect its evidence card and the cited line at the pinned revision.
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
