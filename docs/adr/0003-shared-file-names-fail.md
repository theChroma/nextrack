# Tracks that would share a file name fail

If several different tracks would get the same file name, nextrack downloads only the first one in playlist order and counts the others as failed, with the advice to add a field such as `%(id)s` to `--filename-template`. Nothing but the file name tells nextrack which track an existing file belongs to, so a name has to mean the same track in every run.

## Considered Options

- **Adding a number such as `(2)`**, as many programs do: if the order of the playlist changes, the number can mean a different track, and the next run would skip or replace the wrong one.
- **Stopping the whole run**: a single shared name would keep all other tracks from being downloaded.

## Consequences

- A track that failed keeps its file name for the rest of the run. Otherwise a different track would take it, and the next run would skip the one that failed.
