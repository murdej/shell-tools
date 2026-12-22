# shell-tools

## dudiff

Compares two outputs command `du`. Displays deleted, new, growed and reduced directories and size change.

Example
<pre>
du > 20160515.du
...
du > 20160615.du

dudiff.py 20160515.du 20160615.du
deleted:
                   4 ./d3
new:
                  16 ./d4
growed:
                  52 ./d1
                  48 ./d1/1
reduced:
                  68 ./d2
                   4 .
</pre>

### Options

| Option | Description |
| --- | --- |
| `-h` | Human readable sizes (KiB, MiB, GiB, TiB). |
| `-t GROUPS` | Show only the given groups: `growed`, `reduced`, `new`, `deleted` (comma separated). |
| `-tXYZ` | Abbreviations of `-t`: `-tgn` is the same as `-t growed,new` (`g`, `r`, `n`, `d`). |
| `-l LIMIT` | `N` = at most N items in each group; `10MB`, `5MiB`, `1GiB`, ... = hide items with a smaller difference. |
| `-s` | Run `du .` and save the result to the stats directory. |
| `-c` | Diff of the current directory against the latest saved snapshot. |
| `-c yyyy-m-d[THHMM]` | Diff against the snapshot nearest to the given date. |
| `-s -c [date]` | Save a new snapshot and diff it against a previous one (the latest, or the nearest to the date). |
| `-L`, `--list` | List saved snapshots of the current directory (with `-h` human readable sizes). |
| `--help` | Help, including the snapshot directory in use. |

Snapshots are saved to `~/.local/var/du-stats`. The file name is
`<absolute directory path with / encoded as %2F>__<YYYYMMDDTHHMMSS>.du`, so both the directory and the time can be derived from it.

The directory can be changed in `~/.config/dudiff.ini` (or `$XDG_CONFIG_HOME/dudiff.ini`):

<pre>
[dudiff]
stats_dir = ~/.local/var/du-stats
</pre>

Examples
<pre>
dudiff.py -s
...
dudiff.py -c -h -tgn -l 10MiB
dudiff.py -c 2026-11-1T0800 -l 20
dudiff.py -sc -h
</pre>

