# chip-sleuth

Watches public GitHub posts, code, papers and official records for export-controlled NVIDIA chips, including chips that show up under alternate names. The charts are redrawn by the daily run.

## Alternate chip names on GitHub

![Running total of GitHub posts naming each alternate chip name](charts/names.png)

Issues and pull requests whose text says "NVIDIA" and then the name, by the month they were opened. Comments, code and names that were edited out before we counted are missing, so these are low counts. Each run recounts the current month and the one before it; older months keep the count they had. What each name is said to stand for comes from [Promontory Labs](https://promontorylabs.com/blog/chips-1/).

Data: [names.csv](reports/timeline/names.csv). Names: [chips.yaml](chips.yaml).

## What public code says the names mean

[Lines from public code and docs](reports/said_in_code/README.md) that say what an alternate name is, such as "The driver/scheduler labels this H200 device L20X." Searched every day by [said.py](said.py). Platforms named beside the chips, and the pages that show whose they are, are in [machines.yaml](machines.yaml).

## Which system the chips run on

[GitHub issues that show both a chip name and the computer's Linux version](reports/systems/README.md). Some companies run their own version of Linux, and the version number shows it. Searched every day by [systems.py](systems.py), using the list in [systems.yaml](systems.yaml).

## Ordinary names with too much memory

[GitHub issues where a GPU shows an ordinary name but more memory than that model has](reports/memory/README.md), such as an "H800" with 141 GB. Searched every day by [memory.py](memory.py). It can mean the name was changed, or a software fault.

## Posts that lost a chip name

![Running total of GitHub posts that lost a chip name in an edit](charts/edits.png)

The top line counts every post where a person's edit took out a chip name, and most of those are ordinary rewrites. The bottom line counts the posts that pass the rule for the public Chip watch email: the name went and the rest of the sentence stayed, an alternate name was swapped for the real one, or old versions were deleted from the edit history. The rule is in [public_rule.py](public_rule.py). An edit does not say why it was made. Twelve of the 38 projects were added on December 23, 2026 and are only counted from December 21.

Data: [edits.csv](reports/timeline/edits.csv).

## The Entity List

![Entries on the Entity List by the year they were first added](charts/entity_list.png)

Entries that are still on the list, by the earliest date in the entry. Entries that have been taken off are not shown, so this is not a count of everything ever added.

Data: [entity_list.yaml](entity_list.yaml), read from the [regulation text](https://www.ecfr.gov/current/title-15/part-744/appendix-Supplement%20No.%204%20to%20Part%20744).

## What runs

| Workflow | What it does |
|---|---|
| [daily.yml](.github/workflows/daily.yml) | Finds edits that took out chip names, saves copies of recent posts, and updates the charts |
| [post-watch.yml](.github/workflows/post-watch.yml) | Checks code, papers, Hugging Face, public GPU pages, lists of banned chip names, the Entity List and Justice Department releases, then emails what it found |
| [public-issue.yml](.github/workflows/public-issue.yml) | Drafts the weekly public Chip watch issue when there is something to report, with every edit listed on a page in [reports/issues](reports/issues) |

The search for unknown chip names, [new_chips.py](new_chips.py), runs on a Mac.

## What is in `reports/`

Copies of public GitHub posts that name these chips, the edits that took a name out, and screenshots. Posts and edits include the public account names on them. Being listed here means only that a post named a chip or was edited. Many edits are ordinary rewrites.

## Tests

`python3 test_public_rule.py`, `python3 test_public_issue.py` and `python3 test_watchers.py`. None of them needs the network.
