# Interfaces

- `readtime.counting.count_words(text: str) -> int` - number of spoken words; text inside
  [square brackets] is a stage direction and is not counted.
- `readtime.timing.seconds(words: int, wpm: int = 150) -> int` - reading time rounded up to
  whole seconds; `ValueError` for wpm <= 0 or negative words.
- `readtime.timing.clock(seconds: int) -> str` - "mm:ss".
- `readtime.cli.main(argv: list[str]) -> int` - reads the file, prints "<N> words, <mm:ss>",
  returns 0; returns 2 and prints an error when the file cannot be read.
