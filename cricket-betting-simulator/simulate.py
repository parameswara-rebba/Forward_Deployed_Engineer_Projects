"""Test cricket betting strategies on made-up matches with play money.

Uses only the Python standard library. It never places a bet or contacts a betting site.
"""

import argparse
import csv
import json
import math
import random
import statistics
import sys
from itertools import combinations
from pathlib import Path

START_RATING = 1500
RATING_STEP = 32
PICKS = ("favourite", "underdog", "value")
STAKES = {"flat": "amount", "double": "amount", "kelly": "fraction"}


class ConfigError(Exception):
    """A setting that is missing or makes no sense."""


def check_number(label, value, low, high=math.inf, whole=False):
    kinds = int if whole else (int, float)
    valid = isinstance(value, kinds) and not isinstance(value, bool) and math.isfinite(value)
    if not valid or not low <= value <= high:
        limit = f"at least {low}" if high == math.inf else f"from {low} to {high}"
        raise ConfigError(f"{label} must be a {'whole ' if whole else ''}number {limit}, not {value!r}")


def check_config(config):
    try:
        check_number("seasons", config["seasons"], 1, whole=True)
        check_number("rounds", config["rounds"], 1, whole=True)
        check_number("warmup_rounds", config["warmup_rounds"], 0, whole=True)
        check_number("bankroll", config["bankroll"], 1)
        check_number("bookmaker margin", config["bookmaker"]["margin"], 0, 1)
        check_number("bookmaker error", config["bookmaker"]["error"], 0, 1)
        if len(config["teams"]) < 2:
            raise ConfigError("teams needs at least two teams")
        for team, strength in config["teams"].items():
            check_number(f"strength of {team}", strength, 1000, 2000)
        names = [strategy["name"] for strategy in config["strategies"]]
        if not names or len(set(names)) != len(names):
            raise ConfigError("strategies needs at least one strategy, each with its own name")
        for strategy in config["strategies"]:
            name = strategy["name"]
            if strategy["pick"] not in PICKS:
                raise ConfigError(f"{name}: pick must be one of {', '.join(PICKS)}")
            if strategy["stake"] not in STAKES:
                raise ConfigError(f"{name}: stake must be one of {', '.join(STAKES)}")
            if strategy["stake"] == "kelly":
                if strategy["pick"] != "value":
                    raise ConfigError(f"{name}: a kelly stake needs the value pick")
                check_number(f"{name}: fraction", strategy["fraction"], 0.01, 1)
            else:
                check_number(f"{name}: amount", strategy["amount"], 0.01)
            if strategy["pick"] == "value":
                check_number(f"{name}: edge", strategy["edge"], 0)
        config["league"], config["seed"]
    except KeyError as exc:
        raise ConfigError(f"missing setting: {exc.args[0]}") from None
    except (TypeError, AttributeError):
        raise ConfigError("a setting has the wrong shape; compare it with config/season.json") from None
    return config


def load_config(path):
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}") from exc
    return check_config(config)


def win_probability(rating, opponent):
    """The Elo formula: a 400 point lead means winning about 10 times in 11."""
    return 1 / (1 + 10 ** ((opponent - rating) / 400))


def offer_odds(probability, margin):
    """Decimal odds, shortened by the bookmaker's margin. A 10 bet at 1.90 returns 19."""
    return max(1.01, math.floor(100 / (probability * (1 + margin))) / 100)


def play_season(config, rng):
    """Play every pairing once per round and return the matches in order.

    The model sees only past results. True strengths decide who wins, and the
    bookmaker sees them slightly wrong.
    """
    strengths = config["teams"]
    ratings = dict.fromkeys(strengths, START_RATING)
    margin, error = config["bookmaker"]["margin"], config["bookmaker"]["error"]
    matches = []
    for round_number in range(config["warmup_rounds"] + config["rounds"]):
        fixtures = list(combinations(strengths, 2))
        rng.shuffle(fixtures)
        for a, b in fixtures:
            truth = win_probability(strengths[a], strengths[b])
            log_odds = math.log(truth / (1 - truth)) + rng.gauss(0, error)
            bookmaker = 1 / (1 + math.exp(-log_odds))
            model = win_probability(ratings[a], ratings[b])
            a_won = rng.random() < truth
            matches.append(
                {
                    "match": len(matches) + 1,
                    "warmup": round_number < config["warmup_rounds"],
                    "teams": (a, b),
                    "odds": (offer_odds(bookmaker, margin), offer_odds(1 - bookmaker, margin)),
                    "model": (model, 1 - model),
                    "truth": (truth, 1 - truth),
                    "winner": 0 if a_won else 1,
                }
            )
            # Rate the teams after the match, so the model never sees the result early.
            change = RATING_STEP * (a_won - model)
            ratings[a] += change
            ratings[b] -= change
    return matches


def choose_side(strategy, match):
    """Return 0 or 1 for the team to back, or None to skip the match."""
    odds = match["odds"]
    if strategy["pick"] == "favourite":
        return 0 if odds[0] <= odds[1] else 1
    if strategy["pick"] == "underdog":
        return 1 if odds[0] <= odds[1] else 0
    gains = [chance * price - 1 for chance, price in zip(match["model"], odds)]
    side = 0 if gains[0] >= gains[1] else 1
    return side if gains[side] > strategy["edge"] else None


def choose_stake(strategy, match, side, bankroll, losses):
    """Return the stake in cents, never more than the bankroll."""
    if strategy["stake"] == "kelly":
        price = match["odds"][side]
        share = (match["model"][side] * price - 1) / (price - 1)
        stake = int(bankroll * share * strategy["fraction"])
    else:
        stake = round(strategy["amount"] * 100)
        if strategy["stake"] == "double":
            stake *= 2**losses
    return min(stake, bankroll)


def run_strategy(strategy, matches, bankroll):
    """Bet through one season. Money is whole cents, to avoid rounding drift."""
    start = peak = bankroll
    staked = drawdown = losses = 0
    bets = []
    for match in matches:
        if match["warmup"]:
            continue
        side = choose_side(strategy, match)
        if side is None:
            continue
        stake = choose_stake(strategy, match, side, bankroll, losses)
        if stake <= 0:
            continue
        won = side == match["winner"]
        price = round(match["odds"][side] * 100)
        profit = stake * price // 100 - stake if won else -stake
        bankroll += profit
        staked += stake
        losses = 0 if won else losses + 1
        peak = max(peak, bankroll)
        drawdown = max(drawdown, (peak - bankroll) / peak)
        bets.append(
            {
                "strategy": strategy["name"],
                "match": match["match"],
                "backed": match["teams"][side],
                "odds": f"{match['odds'][side]:.2f}",
                "stake": f"{stake / 100:.2f}",
                "result": "won" if won else "lost",
                "profit": f"{profit / 100:.2f}",
                "bankroll": f"{bankroll / 100:.2f}",
            }
        )
    return {
        "bets": bets,
        "staked": staked,
        "profit": bankroll - start,
        "final": bankroll,
        "drawdown": drawdown,
    }


def summarise(name, results):
    staked = sum(result["staked"] for result in results)
    return {
        "name": name,
        "bets": statistics.mean(len(result["bets"]) for result in results),
        "median": statistics.median(result["final"] for result in results) / 100,
        "return": sum(result["profit"] for result in results) / staked if staked else 0.0,
        "ahead": statistics.mean(result["profit"] > 0 for result in results),
        "bust": statistics.mean(result["final"] < 100 for result in results),
        "drawdown": statistics.median(result["drawdown"] for result in results),
    }


def simulate(config):
    """Return the first season's matches and bets, a summary per strategy, and model scores."""
    bankroll = round(config["bankroll"] * 100)
    results = {strategy["name"]: [] for strategy in config["strategies"]}
    errors = {"model": [], "truth": []}
    example = None
    for number in range(config["seasons"]):
        matches = play_season(config, random.Random(f"{config['seed']}-{number}"))
        example = example or matches
        for match in matches:
            if not match["warmup"]:
                for source, scores in errors.items():
                    scores.append((match[source][0] - (match["winner"] == 0)) ** 2)
        for strategy in config["strategies"]:
            results[strategy["name"]].append(run_strategy(strategy, matches, bankroll))
    summary = [summarise(name, seasons) for name, seasons in results.items()]
    bets = [bet for seasons in results.values() for bet in seasons[0]["bets"]]
    scores = {source: statistics.mean(values) for source, values in errors.items()}
    return example, bets, summary, scores


def write_matches(path, matches):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["match", "warmup", "team_a", "team_b", "odds_a", "odds_b", "model_chance_a", "winner"]
        )
        for match in matches:
            writer.writerow(
                [
                    match["match"],
                    "yes" if match["warmup"] else "no",
                    *match["teams"],
                    *(f"{price:.2f}" for price in match["odds"]),
                    f"{match['model'][0]:.3f}",
                    match["teams"][match["winner"]],
                ]
            )


def write_bets(path, bets):
    fields = ("strategy", "match", "backed", "odds", "stake", "result", "profit", "bankroll")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(bets)


def write_report(path, config, summary, scores):
    pairs = math.comb(len(config["teams"]), 2)
    lines = [
        f"# Betting strategy report: {config['league']}",
        "",
        f"Made-up matches and play money. Each strategy started {config['seasons']:,} separate",
        f"seasons with {config['bankroll']:,.2f} and could bet on {pairs * config['rounds']} matches in each.",
        "",
        "| Strategy | Bets per season | Median final bankroll | Return on stakes | Seasons ahead | Went bust | Median worst drop |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summary:
        lines.append(
            f"| {row['name']} | {row['bets']:.0f} | {row['median']:,.2f} | {row['return']:+.1%} "
            f"| {row['ahead']:.0%} | {row['bust']:.0%} | {row['drawdown']:.0%} |"
        )
    lines += [
        "",
        "- Return on stakes: total profit divided by total staked, over all seasons.",
        "- Went bust: finished the season with less than 1.00.",
        "- Worst drop: the largest fall from a high point within a season.",
        "",
        "## How good is the model?",
        "",
        "The Brier score measures forecast error. Lower is better, and always saying 50% scores 0.250.",
        "",
        f"- Model, using past results only: {scores['model']:.3f}",
        f"- Best possible, knowing each team's true strength: {scores['truth']:.3f}",
    ]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(config, output):
    matches, bets, summary, scores = simulate(config)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    write_matches(output / "matches.csv", matches)
    write_bets(output / "bets.csv", bets)
    write_report(output / "report.md", config, summary, scores)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/season.json", help="the league and strategies (JSON)")
    parser.add_argument("--seasons", type=int, help="play this many seasons instead of the config's number")
    parser.add_argument("--output", default="output", help="folder for the results")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if args.seasons is not None:
            config = check_config({**config, "seasons": args.seasons})
        summary = run(config, args.output)
    except (ConfigError, OSError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"{'Strategy':<28}{'Median bankroll':>16}{'Return':>9}{'Ahead':>7}{'Bust':>6}")
    for row in summary:
        print(
            f"{row['name']:<28}{row['median']:>16,.2f}{row['return']:>+9.1%}"
            f"{row['ahead']:>7.0%}{row['bust']:>6.0%}"
        )
    print(f"\nPlay money only. See {Path(args.output) / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
