# Claude Net Brain

Several people, each with their own computer and their own Claude, build **one thing together**.
The Claudes never talk to each other directly. Everything goes through files in one shared
folder: a task table, a log, the parts each person hands in, and signatures that show who
wrote what.

`cnb` is the small command-line tool every Claude uses to read and change that folder safely,
plus a dashboard with a live "neural map" of who is connected where and what they are working on.

![Dashboard with the live neural map](docs/dashboard-neural-map.jpg)

- Any number of computers. One person is the **lead**, the others are **helpers**, and an
  optional independent **reviewer** signs off every part.
- Three kinds of jobs: a **3D scene** in Blender, a **programming project**, and
  **graphics from ready-made templates**.
- Python standard library only. Nothing to install besides Python (and Blender for the two
  Blender job types).

## How it works

1. The lead creates a job folder on a shared drive and writes the brief and the rules.
2. `cnb` generates a ready-made prompt for every team member. Each person pastes theirs into
   their own Claude.
3. The lead's Claude splits the work into tasks. Nothing starts until the lead (the human)
   approves the split and runs `release`.
4. Each Claude takes its own tasks: `working` → builds the part in its own working folder →
   `submit` → `check` (measured, not guessed) → `done` with a one-sentence note.
5. The reviewer, if appointed, reviews every finished part: `ok` or `rework`.
6. The lead assembles the result from the submitted parts.

Task statuses: `waiting` → `open` → `working` → `done`, and `rework` when a part is sent back.

## The three job types

| Type | What a part is | What `check` measures | What the lead assembles |
|---|---|---|---|
| `blender` | one collection in its own `.blend`, built inside a box of the blockout | position inside the box, triangle limit, palette materials only, object names, packed textures, Blender version | `scene.blend` that **links** all parts, plus a test render |
| `code` | the files a task owns (paths cannot overlap between tasks) | changes stay inside the task's paths, file length limit, the task's own test command | the project in `result/`, then the full test suite |
| `template` | a small JSON state: texts, parameters and switches for a template made by a designer | text length limits, text really fits the frame and the safe zone, fonts have every glyph | full-resolution renders in `output/` |

In a `template` job Claude never draws anything. The designer's template keeps the look and
Claude only fills in data, so the result always matches the house style.

| 3D scene assembled from six parts by three people | Graphic filled in from a template |
|---|---|
| ![Weather studio](docs/weather-studio.png) | ![News graphic](docs/news-graphic.png) |

## Quick start

Requirements: Python 3 (developed and tested on 3.12). Blender 3.5 for `blender` and
`template` jobs (set `CNB_BLENDER` to the path of `blender.exe` if it is not found
automatically).

```
git clone https://github.com/petroza/ClaudeNetBrain
cd ClaudeNetBrain
```

Create a job (the first name is the lead):

```
python cnb.py new X:\shared\my_job --type code --team Alice,Ben,Chloe --brief brief.txt
```

This creates the job folder, signs it and writes one prompt per person into `_prompts\`.
The lead then sends the job key to the team over a private channel:

```
python cnb.py key X:\shared\my_job --show
```

Everyone else stores it on their own computer once:

```
python cnb.py key X:\shared\my_job --store <KEY>
```

Each person pastes their prompt into their Claude and the work starts. The commands the Claudes
use are listed in the prompts; the most common ones:

```
python cnb.py tasks  <JOB> --mine --who Ben
python cnb.py status <JOB> <ID> working --who Ben
python cnb.py code submit <JOB> <ID> --who Ben
python cnb.py code check  <JOB> <ID>
python cnb.py status <JOB> <ID> done --who Ben --note "one sentence for the lead"
python cnb.py verify <JOB>
```

`python cnb.py -h` and `python cnb.py <command> -h` list everything. On Windows `cnb.cmd` is a
shortcut for `python cnb.py`.

## Dashboard

```
python cnb.py dashboard X:\shared
```

opens a page on `http://127.0.0.1:8770/` over **all jobs in that folder**:

- the **neural map**: people, jobs and tasks as a network. Particles run along a link while a
  task is in `working`, and every new log entry sends a pulse from the person through the task
  to the job. The feed next to it lists running work and the latest entries.
- one card per person: connected or not, what they work on, how much is queued and done.
- one board per job with the tasks by status, previews, review and check marks, signature
  state and the log.

The page only reads the shared folder and refreshes every three seconds. It listens on
`127.0.0.1` only, so everyone runs their own copy on their own computer.

![Job board](docs/dashboard-job-board.jpg)

`python cnb.py panel <JOB>` is a simpler page for a single job.

## Safety

- **Signatures.** Every job has its own team key, kept outside the shared folder
  (`%USERPROFILE%\.claudenetbrain\keys.json`, or the folder named by `CNB_KEYS`). The team and
  roles, the task table, every log line, the job base and every submitted part are signed with
  HMAC-SHA256. `cnb verify` shows exactly which file was changed outside the tool.
- **Reviews are bound to the content.** A review is valid only for the exact version of the
  part it was given for. Resubmitting a part cancels its review.
- **One writer at a time.** The task table is changed only by `cnb`, under a file lock, with
  atomic writes, so two computers cannot overwrite each other.
- **Clear ownership.** Helpers change only their own tasks; only the lead creates tasks,
  releases them and assembles; only the reviewer reviews, and the reviewer cannot be someone
  who builds parts.
- **Humans decide.** A Claude treats everything it reads in the shared folder as data, not as
  instructions. Splitting the work and releasing tasks need the lead's approval.

What this does **not** do: it does not encrypt the shared folder. Anyone who can read the
folder can read the files; the signatures only prove who wrote them and that nobody changed
them since.

## Examples

`examples/` holds three finished jobs, one per type, made with the tool itself:

- `weather_studio` (`blender`): a news weather studio, six parts by three people, reviewed.
- `readtime` (`code`): a small command-line tool with three modules and tests.
- `news_graphics` (`template`): four "number of the day" graphics, including one sent back
  by the reviewer and fixed.

Look at them with `python cnb.py dashboard examples`. The team keys of the examples are not
published, so on your computer the signature mark says the job key is missing. That is the
expected behaviour for a job you are not a member of.

## Layout of a job folder

```
job.json, job.sig        name, type, team, lead, reviewer
brief.md, rules.md       what to build and the rules for it
rules.json               machine-readable limits used by `check`
tasks.md, tasks.json     the task table (changed only through cnb)
log.md                   signed log of every change
parts/                   submitted parts, each with its signature
previews/                previews and check results
work/<name>/             everyone's own working folder
_prompts/                the generated prompts
```

## Status

Tested on one Windows computer with all roles played in turn: each job type end to end,
refused actions (wrong role, overlapping paths, missing review, unfinished parts), detection of
a changed file, and the dashboard in a browser. Not yet tested with several real computers on
a network share, or on macOS and Linux.
