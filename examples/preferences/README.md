# work-map · display settings demo

Change the theme, then reopen the settings. The map shows where both actions write and read the same storage key in the code.

Run it from the repository root with Python 3.9 or later and Git.

```sh
python3 viewer/map.py . viewer/preferences.json
```

1. Open the local address printed in the terminal and pick **Dark**.
2. Select **See where the theme you just changed is saved** and follow the three lines: screen, state and storage.
3. Go back to **Try the setting** and select **Reopen the settings**. The same theme shows.
4. Select **See the line read on reopen** to see the read path. The two links on the map switch between the paths.

Use Tab and Enter to pick a step. On a narrow screen, focus moves to the selected code evidence.
The previous and next buttons read the neighbouring lines. A file link opens that line at the pinned commit in a new tab.
Stop the server with Ctrl-C.

## Three questions to answer on screen

| Use | Question | Answer on the map |
| --- | --- | --- |
| Code search | Which line asks to save the picked theme? | state.js line 3 calls saveTheme in the state step. |
| Learning the flow | Where do the two paths meet? | storage.js line 6 writes example.theme and line 2 reads the same key. They are two separate points. |
| Work status | In the sample workspace, what should you open first? | While it waits for a person, open the storage.js change evidence. Who changed it is unknown. |

## Run it as a separate copy

Copy the five example files (HTML, CSS, JS) and viewer/map.py, index.html, map.css, map.js and preferences.json, keeping the same relative folders.
Commit the example sources in a new Git repository, then set `commit` in preferences.json to that commit's 40-character hash.
The command above then serves the settings app and the map from one demo server.
In the demo, the activity API answers 404. For live activity on your own repository, run a normal route JSON instead.
