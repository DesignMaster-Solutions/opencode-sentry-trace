# Parking meter

Times are minutes since midnight. A stay may cross midnight: end < start means the next day.

1. `minutes(start, end)` is the length of the stay. Equal times are 0 minutes.
2. The first 15 minutes are free. After that the whole stay is charged, in blocks of 30 minutes, rounded up.
3. A block costs 150 cents, or 100 on weekends. The most one stay can cost is 1800 cents.
4. `ticket` returns the plate in capital letters without spaces or dashes, and raises ValueError when nothing is left.
