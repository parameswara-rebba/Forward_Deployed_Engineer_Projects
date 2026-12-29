import copy
import csv
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import simulate  # noqa: E402

CONFIG = simulate.load_config(ROOT / "config" / "season.json")


def match(odds=(2.0, 2.0), model=(0.5, 0.5), winner=0, warmup=False):
    return {
        "match": 1, "warmup": warmup, "teams": ("A", "B"),
        "odds": odds, "model": model, "winner": winner,
    }


def strategy(**settings):
    return {"name": "Test", "pick": "favourite", "stake": "flat", "amount": 10, **settings}


class OddsTest(unittest.TestCase):
    def test_win_probability(self):
        self.assertEqual(simulate.win_probability(1500, 1500), 0.5)
        self.assertAlmostEqual(simulate.win_probability(1900, 1500), 10 / 11)

    def test_margin_shortens_the_odds(self):
        self.assertEqual(simulate.offer_odds(0.5, 0), 2.0)
        self.assertEqual(simulate.offer_odds(0.5, 0.05), 1.9)
        self.assertEqual(simulate.offer_odds(0.999, 0.05), 1.01)


class SeasonTest(unittest.TestCase):
    def test_every_pair_meets_once_per_round(self):
        matches = simulate.play_season(CONFIG, random.Random(1))
        self.assertEqual(len(matches), 28 * 4)
        self.assertEqual(sum(m["warmup"] for m in matches), 28)

    def test_model_starts_with_no_knowledge_of_true_strength(self):
        first = simulate.play_season(CONFIG, random.Random(1))[0]
        self.assertEqual(first["model"], (0.5, 0.5))


class StrategyTest(unittest.TestCase):
    def test_win_and_loss_are_settled_in_cents(self):
        matches = [match(odds=(1.85, 2.0)), match(odds=(1.85, 2.0), winner=1)]
        result = simulate.run_strategy(strategy(), matches, 10000)
        self.assertEqual([bet["profit"] for bet in result["bets"]], ["8.50", "-10.00"])
        self.assertEqual(result["final"], 9850)
        self.assertEqual(result["staked"], 2000)
        self.assertAlmostEqual(result["drawdown"], 1000 / 10850)

    def test_doubling_resets_after_a_win(self):
        matches = [match(winner=w) for w in (1, 1, 0, 1)]
        result = simulate.run_strategy(strategy(stake="double"), matches, 100000)
        self.assertEqual([bet["stake"] for bet in result["bets"]], ["10.00", "20.00", "40.00", "10.00"])

    def test_betting_stops_when_the_money_runs_out(self):
        result = simulate.run_strategy(strategy(), [match(winner=1)] * 5, 2500)
        self.assertEqual([bet["stake"] for bet in result["bets"]], ["10.00", "10.00", "5.00"])
        self.assertEqual(result["final"], 0)

    def test_value_bets_need_the_edge(self):
        value = strategy(pick="value", edge=0.05)
        self.assertIsNone(simulate.choose_side(value, match(model=(0.52, 0.48))))
        self.assertEqual(simulate.choose_side(value, match(model=(0.4, 0.6))), 1)

    def test_kelly_stake(self):
        # Full Kelly at even money with a 60% chance is 20% of the bankroll.
        kelly = strategy(pick="value", edge=0, stake="kelly", fraction=0.25)
        self.assertAlmostEqual(
            simulate.choose_stake(kelly, match(model=(0.6, 0.4)), 0, 100000, 0), 5000, delta=1
        )

    def test_warmup_matches_are_not_bet_on(self):
        result = simulate.run_strategy(strategy(), [match(warmup=True)], 10000)
        self.assertEqual(result["bets"], [])


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name)

    def test_same_seed_gives_the_same_files(self):
        config = {**CONFIG, "seasons": 5}
        for name in ("one", "two"):
            simulate.run(config, self.output / name)
        for name in ("matches.csv", "bets.csv", "report.md"):
            self.assertEqual(
                (self.output / "one" / name).read_bytes(), (self.output / "two" / name).read_bytes()
            )

    def test_bets_file_matches_the_match_results(self):
        simulate.run({**CONFIG, "seasons": 1}, self.output)
        with open(self.output / "matches.csv", encoding="utf-8", newline="") as handle:
            winners = {row["match"]: row["winner"] for row in csv.DictReader(handle)}
        with open(self.output / "bets.csv", encoding="utf-8", newline="") as handle:
            bets = list(csv.DictReader(handle))
        self.assertTrue(bets)
        for bet in bets:
            self.assertEqual(bet["result"] == "won", bet["backed"] == winners[bet["match"]])

    def test_the_margin_costs_money(self):
        def favourite_return(margin):
            config = {**CONFIG, "seasons": 300, "bookmaker": {"margin": margin, "error": 0}}
            return simulate.simulate(config)[2][0]["return"]

        self.assertAlmostEqual(favourite_return(0), 0, delta=0.02)
        self.assertAlmostEqual(favourite_return(0.1), 1 / 1.1 - 1, delta=0.02)


class ConfigTest(unittest.TestCase):
    def test_bad_settings_are_explained(self):
        cases = {
            "seasons": lambda c: c.update(seasons=0),
            "missing setting: teams": lambda c: c.pop("teams"),
            "at least two teams": lambda c: c.update(teams={"A": 1500}),
            "pick must be one of": lambda c: c["strategies"][0].update(pick="lucky"),
            "needs the value pick": lambda c: c["strategies"][4].update(pick="favourite"),
            "own name": lambda c: c["strategies"][1].update(name=c["strategies"][0]["name"]),
            "margin": lambda c: c["bookmaker"].update(margin="5%"),
            "error must be": lambda c: c["bookmaker"].update(error=float("inf")),
            "wrong shape": lambda c: c.update(teams=["A", "B"]),
        }
        for message, damage in cases.items():
            config = copy.deepcopy(CONFIG)
            damage(config)
            with self.subTest(message), self.assertRaisesRegex(simulate.ConfigError, message):
                simulate.check_config(config)


if __name__ == "__main__":
    unittest.main()
