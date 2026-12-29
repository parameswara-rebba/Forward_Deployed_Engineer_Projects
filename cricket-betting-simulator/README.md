# Cricket betting simulator

## The scenario

Straight Bat, a fictional sports magazine, wants to show its readers what
really happens to popular betting strategies. They need numbers they can
explain and repeat, without anyone risking money.

Everything here is made up: the teams, the matches, and the money. The program
never places a bet or contacts a betting site.

## What it does

1. Plays T20 seasons between teams with hidden true strengths.
2. Sets bookmaker odds for each match, with a margin built in.
3. Estimates each team's chance of winning from past results only, using Elo
   ratings. The first round is a warm-up with no bets.
4. Runs five strategies through 1,000 seasons and compares them.

## Run it

You need Python 3.9 or later and nothing else. On Windows, use `py` if `python`
is not found. From this folder:

```
python simulate.py
```

It takes a few seconds, prints a summary, and writes three files to `output/`:

| File | What is in it |
| --- | --- |
| `report.md` | The comparison of strategies, and how good the model's forecasts are |
| `matches.csv` | Every match in the first season: odds, the model's estimate, and the winner |
| `bets.csv` | Every bet in the first season, so you can check the results by hand |

The same config gives the same results each time. Add `--seasons 50` for a
quicker, rougher run.

## What the sample shows

| Strategy | Return on stakes | Seasons ahead | Went bust |
| --- | ---: | ---: | ---: |
| Always the favourite | -5.1% | 27% | 0% |
| Always the underdog | -4.5% | 37% | 0% |
| Double after a loss | -5.4% | 46% | 14% |
| Model value, flat stake | -3.6% | 39% | 0% |
| Model value, quarter Kelly | -3.4% | 28% | 0% |

Every strategy loses on average, because of the bookmaker's margin. Doubling
after a loss finishes ahead most often, but it is also the only one that goes
bust. The model loses a little less, but it knows less than the bookmaker, so
many of the "value" bets it finds are its own mistakes.

These results describe this made-up league, not real cricket.

## Run the tests

```
python -m unittest discover tests
```

## Change the league or the strategies

Edit `config/season.json`. No code changes are needed.

- `teams`: true strengths, from 1000 to 2000. A 400 point lead means winning
  about 10 times in 11.
- `bookmaker`: `margin` is the bookmaker's cut, so 0.05 is 5%. `error` is how
  wrong the bookmaker is about the teams, from 0 (never) to 1 (very).
- `strategies`: combine a `pick` with a `stake`.

| Setting | Choices |
| --- | --- |
| `pick` | `favourite`, `underdog`, or `value` (bet only when the model expects a profit above `edge`) |
| `stake` | `flat` (always `amount`), `double` (`amount`, doubled after each loss), or `kelly` (a `fraction` of the Kelly stake, with the `value` pick only) |

Try a `margin` of 0 and a larger `error` to see how wrong a bookmaker has to be
before the model makes money.

## Ideas for extending it

- Learn the ratings from a file of real past results.
- Add home advantage, the toss, or matches with no result.
- Show each strategy's bankroll over the season as a chart.
