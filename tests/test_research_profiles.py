"""Research records are inputs. Published metadata and game settings have their own owners."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog as db
import research_profiles as research
from research_profiles import normalized_game, profiles


def fact(gid, name="Example", project="example/adapter", **kw):
    return project, {"game_id": gid, "name": name, "api": "dx11", "route": "native",
                     "fields": [{"field": "depth"}], **kw}


def published(gid, **kw):
    return {"game_id": gid, "name": {"en": "Published", "zh": "原名"}, "app_id": None,
            "platforms": [], "executables": [], "engine": None, "engine_version": None,
            "apis": ["vulkan"], "routes": ["native"], "settings": [], "rule_ids": [], **kw}


class ProfileTests(unittest.TestCase):
    def test_sourced_identity_needs_no_rendering_fields(self):
        info = {"app_id": "74123", "executables": ["ExampleGame.exe"], "apis": ["dx12"]}
        with patch.dict(research.NAMES["supplements"], {"example-single": info}):
            rows = [fact("example-single", fields=[], api=None, route=None)]
            game = profiles(rows, {})["example-single"]
            self.assertEqual(game["app_id"], "74123")
            self.assertEqual(game["apis"], ["dx12"])
            self.assertFalse(game["routes"] or game["rule_ids"])

    def test_variants_join_independently_of_project_order(self):
        rows = [fact("project-diva-mega-mix", "Project Diva Mega Mix", executables=["DIVAMEGAMIX.EXE"]),
                fact("hatsune-miku-project-diva-mega-mix", "Hatsune Miku: Project DIVA Mega Mix+"),
                fact("diva-mega-mix-plus", engine="SEGA", executables=["DivaMegaMix.exe"]),
                fact(" Need-For-Speed-2016 ", "Need for Speed 2016"),
                fact("need-for-speed-2015", "Need for Speed (2015)", executables=["NFS16.exe"]),
                fact("l-a-noire"), fact("LA-NOIRE"), fact("迷失"), fact("stray", "Stray")]
        inputs = deepcopy(rows)
        games = profiles(rows, {})
        self.assertEqual(set(games), {"diva-mega-mix-plus", "need-for-speed-2015", "la-noire", "stray"})
        self.assertEqual(games["la-noire"]["name"], {"en": "L.A. Noire", "zh": "黑色洛城"})
        self.assertEqual(games["stray"]["name"], {"en": "Stray", "zh": "迷失"})
        self.assertEqual(len(games["diva-mega-mix-plus"]["executables"]), 1)
        self.assertEqual(games["diva-mega-mix-plus"]["engine"], "SEGA")
        self.assertEqual(games["need-for-speed-2015"]["executables"], ["NFS16.exe"])
        self.assertEqual(profiles(rows[::-1], {}), games)
        self.assertEqual(profiles(rows, games), games)
        self.assertEqual(inputs, rows)

    def test_shared_module_is_not_a_game_or_an_individual_installment(self):
        for row in (fact(None, "Stray", executables=["Stray.exe"]),
                    fact("atelier-ryza-dx", project="GreatDanish1026/renodx"),
                    fact("metro-redux", project="Filoppi/Luma-Framework"),
                    fact("game", "Game.exe"), fact("Game.exe"), fact("module.dll"), fact("../unsafe"), fact("CON")):
            self.assertIsNone(normalized_game(*row))
        ids = ["atelier-ryza-1-dx", "atelier-ryza-2-dx", "atelier-ryza-3-dx",
               "skyrim-special-edition", "skyrim-vr", "between-horizons", "between-horizons-demo"]
        self.assertEqual(set(profiles([fact(i) for i in ids], {})), set(ids))

    def test_published_settings_identity_and_verified_routes_survive(self):
        setting = dict(id="test", fields=["motion"], en="Keep", zh="保留", evidence_ids=["proof"])
        current = {"stray": published("stray", engine="Unreal Engine", engine_version="4.27",
                                      settings=[setting], rule_ids=["rule"], app_id="123",
                                      platforms=["steam"], executables=["Stray.exe"])}
        rows = [fact("STRAY", engine="Unreal Engine", engine_version="4.27.2", app_id="321",
                     executables=["stray.exe", "Stray-Win64-Shipping.exe"])]
        game = profiles(rows, current)["stray"]
        self.assertEqual(game, {**current["stray"], "executables": ["Stray.exe", "Stray-Win64-Shipping.exe"]})
        game["settings"][0]["fields"].append("depth")
        self.assertEqual(setting["fields"], ["motion"])
        self.assertEqual(current["stray"]["executables"], ["Stray.exe"])

    def test_reviewed_supplements_only_fill_gaps_in_existing_games(self):
        existing = {"baldurs-gate-3": published("baldurs-gate-3", executables=["BG3.exe"]),
                    "batman-arkham-city": published("batman-arkham-city", engine="Custom"),
                    "the-witcher-3": published("the-witcher-3")}
        games = profiles([], existing)
        self.assertEqual(set(existing), set(games))
        self.assertEqual(games["baldurs-gate-3"]["executables"], ["BG3.exe", "bg3_dx11.exe"])
        self.assertEqual(games["baldurs-gate-3"]["apis"], ["vulkan"])
        self.assertIsNone(games["batman-arkham-city"]["engine_version"])
        self.assertEqual(games["the-witcher-3"]["engine"], "REDengine")
        self.assertEqual(games["the-witcher-3"]["engine_version"], "3")

    def test_no_cross_game_join_on_shared_exe_or_name(self):
        rows = [fact("first", executables=["Shared.exe", "Game.exe", "first.exe", "x/Game.exe"]),
                fact("second", executables=["SHARED.EXE", "launcher.exe", "Second.dll", "Known.exe"])]
        current = {"published": published("published", executables=["known.exe"])}
        games = profiles(rows, current)
        self.assertEqual(games["first"]["executables"], ["first.exe"])
        self.assertEqual(games["second"]["executables"], [])
        self.assertEqual(games["published"], current["published"])

    def test_ambiguous_metadata_stays_in_source(self):
        rows = [fact("beat-saber", engine="Unity", engine_version="2022.3"),
                fact("beat-saber", engine="Unity", engine_version="6000.3"),
                fact("other", engine="A", engine_version="1", app_id="111"),
                fact("other", engine="B", engine_version="2", app_id="222")]
        games = profiles(rows, {})
        self.assertEqual(games["beat-saber"]["engine"], "Unity")
        self.assertIsNone(games["beat-saber"]["engine_version"])
        for key in ("engine", "engine_version", "app_id"):
            self.assertIsNone(games["other"][key])
        self.assertEqual(games["other"]["name"]["zh"], "Example")
        self.assertEqual(games["other"]["platforms"], [])

    def test_identity_only_and_translated_paths_do_not_certify_a_route(self):
        rows = [fact("unrelated", fields=[], api=None),
                fact("abzu", engine="Unreal Engine", executables=["AbzuGame.exe"], fields=[]),
                fact("translated", route="dgvoodoo"),
                fact("multi", api="dx9ex", route="bridge", app_id="333", zh="示例"),
                fact("multi", api="dx12", route="carrier"),
                fact("multi", api=None)]
        games = profiles(rows, {})
        self.assertNotIn("unrelated", games)
        for gid in ("abzu", "translated"):
            for key in ("apis", "routes", "rule_ids", "settings"):
                self.assertEqual(games[gid][key], [])
        self.assertEqual(games["multi"]["name"]["zh"], "示例")
        self.assertEqual(games["multi"]["platforms"], ["steam"])
        self.assertCountEqual(games["multi"]["apis"], ["dx9ex", "dx12"])
        self.assertCountEqual(games["multi"]["routes"], ["bridge", "carrier"])
        for game in games.values():
            db.check(game, "game")


if __name__ == "__main__":
    unittest.main()
