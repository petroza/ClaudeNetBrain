# Tasks - readtime

Do not edit this table by hand. The `cnb status` command changes it (it locks the file so that several computers do not overwrite each other).
Statuses: waiting -> open -> working -> done; the lead may send done -> rework.

| ID | What to build | Who | Status | Note |
|---|---|---|---|---|
| COUNTING | Word counting: count_words, ignoring [stage directions] | Ben | done | Words may contain apostrophes and hyphens; bracketed directions are removed before counting. |
| TIMING | Reading time: seconds (rounded up) and clock (mm:ss) | Chloe | done | seconds() rounds up; ValueError for wpm <= 0 and negative words. |
| CLI | Command line: main(argv) with --wpm, prints '<N> words, <mm:ss>' | Alice | done | Uses argparse; unreadable file returns 2 with a message on stderr. |
