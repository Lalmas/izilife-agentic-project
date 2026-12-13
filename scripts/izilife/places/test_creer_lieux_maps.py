import json
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
import createur_lieux

import creer_lieux_maps as agent
from google_hours_agent import read_current_hours
from location_package import issues, VERSION


class MapsImportTest(unittest.TestCase):
    def setUp(self):
        self.row = {"ville":"lille","nom":"Café Test","cible":"LIEU"}
        self.info = {"name":"Café Test", "address":"12 av. du Parc, 59000 Lille", "category":"Café",
                     "url":"https://www.google.com/maps/place/Cafe+Test", "point":None}

    def test_no_google_and_no_coords(self):
        obj, notes = agent.build(self.row, self.info, Mock(return_value=None))
        self.assertIsNone(obj["google_place_id"])
        self.assertIsNone(obj["latitude"])
        self.assertNotIn("days", obj)
        self.assertTrue(notes)
        self.assertEqual([], issues({"schema_version":VERSION, "objects":[obj]}))

    def test_url_only(self):
        obj, _ = agent.build({"cible":"lieu","url_maps":self.info["url"]}, dict(self.info, point=(50.6,3)))
        self.assertEqual("lille", obj["city_ref"])
        self.assertEqual("cafe-test", obj["string_id"])

    def test_coordinates_are_optional_together_and_zero_longitude_is_valid(self):
        get = Mock()
        obj, _ = agent.build(dict(self.row, latitude="50,60", longitude="0", google_place_id="ChIJ0123456789"),
                             self.info, get)
        self.assertEqual((50.6,0), (obj["latitude"],obj["longitude"]))
        self.assertEqual("ChIJ0123456789", obj["google_place_id"])
        get.assert_not_called()
        for row in ({"latitude":"51"}, {"latitude":"91","longitude":"1"}, {"latitude":"nan","longitude":"1"}):
            with self.assertRaises(ValueError):
                agent.build(dict(self.row, **row), self.info, get)

    def test_conflicts(self):
        for row in ({"ville":"arras"}, {"adresse":"11 avenue du Parc"}, {"code_postal":"62000"},
                    {"google_place_id":"ChIJ0000000000"}, {"latitude":"49","longitude":"3"}):
            with self.assertRaises(ValueError):
                agent.build(dict(self.row, **row), dict(self.info, google_id="ChIJ1111111111",point=(50.6,3)))

    def test_geoplateforme(self):
        response = Mock()
        feature = {"properties":{"name":"12 avenue du Parc","type":"housenumber","city":"Lille","postcode":"59000","score":.9},
                   "geometry":{"coordinates":[3.01,50.61]}}
        response.json.return_value = {"features":[feature]}
        lookup = lambda: agent.geocode("12 av. du Parc", "lille", "59000", Mock(return_value=response))
        self.assertEqual((50.61,3.01), lookup())
        response.json.return_value["features"].append(dict(feature,geometry={"coordinates":[3.02,50.61]}))
        self.assertIsNone(lookup())
        response.json.return_value = {"features":[feature]}
        feature["properties"]["type"]="street"
        self.assertIsNone(lookup())

    def test_maps_id_never_uses_cid_or_camera(self):
        self.assertFalse(agent.maps_url("https://www.google.com.other.org/maps/place/Foo"))
        self.assertTrue(agent.maps_url("https://maps.app.goo.gl/example"))
        self.assertEqual("", agent.explicit_id("https://google.com/maps/place/X/@51.4,3.1/data=!1s0x12:0x98"))
        self.assertEqual("ChIJaaaaaaaaaa",agent.explicit_id("https://www.google.com/maps/search/?query_place_id=ChIJaaaaaaaaaa"))

    def test_sheet(self):
        sheet = Mock()
        sheet.iter_rows.return_value = iter([("NOM","URL_MAPS","STATUT","LONGITUDE","LATITUDE","GOOGLE_PLACE_ID"),
            ("A",None,"skip",None,None,None), (None,self.info["url"],"pending",0,51,None),
            ("B",None,"done",None,None,None),("D",None,"review",None,None,None)])
        rows = list(agent.pending(sheet))
        self.assertEqual(1,len(rows))
        self.assertEqual("0",rows[0][1]["longitude"])
        self.assertEqual(3,rows[0][0])

    def test_required_target_before_lookup_and_dispatch(self):
        for value in (None, "", "PLACE", "SHOP", "AUTO", "autre"):
            with self.assertRaisesRegex(ValueError, "CIBLE"):
                agent.build(dict(self.row,cible=value,type_impose="SHOP"), self.info)
        post = Mock()
        with self.assertRaisesRegex(ValueError, "CIBLE"):
            agent.send({"kind":"AUTO"},"local",True,post)
        post.assert_not_called()

    def test_template_and_legacy_reader(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.xlsx"
            with patch.object(createur_lieux, "get_curate_file", return_value=path), patch.object(createur_lieux, "log"):
                createur_lieux.create_template("lille")
            book = openpyxl.load_workbook(path)
            sheet = book["Lieux"]
            self.assertEqual("CIBLE", sheet["O1"].value)
            self.assertIn('"LIEU,EQUIPMENT,PAGE"', [d.formula1 for d in sheet.data_validations.dataValidation])
            sheet["H5"] = "pending"
            sheet["A6"] = "Ancienne ligne"
            self.assertEqual(["Ancienne ligne"], [r["nom"] for r in createur_lieux.read_pending_rows(sheet)])
            self.assertEqual("PAGE", list(agent.pending(sheet))[0][1]["cible"])
            book.close()

    def test_mixed_workbook_reviews_missing_target_before_collect(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.xlsx"
            out = path.with_suffix(".json")
            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = "Lieux"
            sheet.append(["NOM","CIBLE","VILLE","TYPE_IMPOSE"])
            sheet.append(["Ligne incomplète",None,"lille","SHOP"])
            sheet.append(["Café Test","LIEU","lille",None])
            sheet.append(["Association","PAGE","lille",None])
            book.save(path)
            book.close()
            infos = [dict(self.info,point=(50.6,3)),
                     dict(self.info,name="Association",category="Association",point=(50.61,3.01))]
            argv = ["agent","--file",str(path),"--out",str(out),"--apply","--env","local"]
            with patch("sys.argv",argv), patch("playwright.sync_api.sync_playwright"), \
                    patch("location_package.load_env"), patch.object(agent,"collect",side_effect=infos) as collect, \
                    patch.object(agent,"send",return_value={"created":True}) as send, \
                    self.assertRaises(SystemExit) as stopped:
                agent.main()
            self.assertEqual(2, stopped.exception.code)
            self.assertEqual(2,collect.call_count)
            self.assertEqual(["LIEU","PAGE"],[call.args[0]["kind"] for call in send.call_args_list])
            self.assertEqual(["LIEU","PAGE"],[o["kind"] for o in json.loads(out.read_text("utf-8"))["objects"]])
            report = json.loads(out.with_suffix(".report.json").read_text("utf-8"))
            self.assertEqual(["review","created","created"],[entry["status"] for entry in report])
            self.assertIn("CIBLE",report[0]["error"])

    def test_page_and_equipment(self):
        info = dict(self.info,category="Association ou organisation",days=[{"day_id":1}],
                    site="https://example.org",phone="0320000000")
        page, _ = agent.build(dict(self.row,cible="Page",username="mon-asso",lien_1=info["site"]),
                              info, lambda *args:None)
        self.assertEqual(("PAGE","mon-asso","association_or_organization"),
                         (page["kind"],page["username"],page["category_label"]))
        self.assertEqual([info["site"]],page["links"])
        self.assertNotIn("days",page)
        self.assertFalse(issues({"schema_version":VERSION, "objects":[page]}))
        post = Mock(return_value={"success":True,"dry_run":False,"results":[{"kind":"PAGE","page_id":44}]})
        self.assertEqual(44,agent.send(page,"local",True,post)["page_id"])
        payload = json.loads(post.call_args.args[1]["payload"])["objects"][0]
        self.assertEqual("PAGE",payload["kind"])
        self.assertEqual("0320000000",payload["phone_number"])
        with self.assertRaisesRegex(RuntimeError, "Type BO"):
            agent.send(dict(page, kind="LIEU"),"local",True,post)
        for parent in ("","jardin"):
            eq, _ = agent.build(dict(self.row,cible="Équipement",in_on_place_ref=parent),
                                dict(info,category="Statue",point=(50.61,3.01)))
            self.assertEqual(("EQUIPMENT","PLACE" if parent else "CITY",parent or "lille"),
                             (eq["kind"],eq["scope_type"],eq["scope_ref"]))
            self.assertNotIn("days",eq)
            self.assertFalse(issues({"schema_version":VERSION, "objects":[eq]}))

    def test_only_direct_package_no_paid_endpoint(self):
        obj, _ = agent.build(dict(self.row,type_impose="SHOP", category_string_id="cafe"), self.info, lambda *args:None)
        for apply in [False,True]:
            post = Mock(return_value={"success":True,"dry_run":not apply,"plan":[{"kind":"SHOP","would_create":True}],"results":[{"kind":"SHOP","id":42}]})
            agent.send(obj,"local",apply,post)
            post.assert_called_once()
            endpoint, form, env = post.call_args.args
            self.assertEqual("/scraper/agentApplyLocationPackage",endpoint)
            self.assertEqual("0" if apply else "1",form["dry_run"])
            self.assertEqual("LIEU",json.loads(form["payload"])["objects"][0]["kind"])
        obj["review_status"]="needs_review"
        with self.assertRaises(ValueError):
            agent.send(obj, "local", True, Mock())

    def test_hours_no_invented_days(self):
        page = Mock()
        page.locator.return_value.first.is_visible.return_value=False
        rows = ["lundi Fermé", "mardi 09:00–12:30 14:00–18:00", "mercredi 18:00–02:00", "jeudi Fermé",
                "vendredi 08:00–13:00","samedi Fermé","dimanche Fermé"]
        page.locator.return_value.all_inner_texts.return_value = rows
        days = read_current_hours(page,"X","",strict=True)["days"]
        self.assertEqual(1,days[0]["closing_day"])
        self.assertEqual("14:00",days[1]["reopening_hour"])
        self.assertEqual(1,days[2]["is_overnight"])
        page.locator.return_value.all_inner_texts.return_value = rows[:1]
        with self.assertRaises(RuntimeError):
            read_current_hours(page,"X","",strict=True)
        for extra in ["lundi 10:00–17:00", "lundi 10:00–12:00 14:00–16:00 18:00–21:00"]:
            page.locator.return_value.all_inner_texts.return_value = rows+[extra]
            with self.assertRaises(ValueError):
                read_current_hours(page,"X","",strict=True)


if __name__ == "__main__":
    unittest.main()
