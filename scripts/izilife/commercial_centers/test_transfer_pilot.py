import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from openpyxl import load_workbook
from transfer_pilot import PROMOTE_EVENT_ENDPOINT, init, main, process

class TransferPilotTest(unittest.TestCase):
    def test_plan_then_apply_uses_frozen_hash_and_confirmation(self):
        root=Path(__file__).resolve().parents[3]/"tmp";root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path=Path(tmp)/"transfer.xlsx";init(path);wb=load_workbook(path);ws=wb["Transferts"]
            ws["B2"]="source";ws["D2"]="destination";wb.save(path)
            plan={"can_apply":True,"plan_hash":"a"*64,"actions":[],"blockers":[]}
            with patch("transfer_pilot.post",return_value={"plan":plan}):process(path,"local",False)
            wb=load_workbook(path);ws=wb["Transferts"];self.assertEqual("planned",ws["J2"].value);self.assertEqual("a"*64,ws["L2"].value)
            ws["I2"]="APPLY";ws["J2"]="pending";wb.save(path);captured={}
            def fake_post(env,endpoint,payload):captured.update(payload);return {"success":True,"result":{"source_archived":True}}
            with patch("transfer_pilot.post",side_effect=fake_post):process(path,"local",True)
            self.assertEqual("LOCATION_TRANSFER_APPLY",captured["confirm_apply"]);self.assertEqual("a"*64,captured["plan_hash"])
            self.assertEqual("done",load_workbook(path)["Transferts"]["J2"].value)

    def test_existing_planned_event_row_applies_in_one_call_without_location_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "transfer.xlsx"
            init(path)
            workbook = load_workbook(path)
            sheet = workbook["Transferts"]
            values = {
                "A2": "EVENT", "B2": "event-source", "C2": "EVENT_SERIE", "E2": "CREATE",
                "I2": "APPLY", "J2": "planned",
            }
            for cell, value in values.items():
                sheet[cell] = value
            workbook.save(path)
            workbook.close()
            result = {"success": True, "event_id": 25, "target_id": 10, "source_archived": False}
            with patch("transfer_pilot.post", return_value=result) as post:
                process(path, "prod", True, allow_location_apply=False)
            post.assert_called_once_with("prod", PROMOTE_EVENT_ENDPOINT, {
                "event_ref": "event-source", "target_type": "EVENT_SERIE", "destination_mode": "CREATE",
                "target_string_id": "", "target_name": "", "apply": True,
            })
            workbook = load_workbook(path)
            self.assertEqual("done", workbook["Transferts"]["J2"].value)
            workbook.close()

    def test_direct_annual_celebration_runs_with_one_explicit_command(self):
        argv = [
            "transfer_pilot.py", "event", "--env", "prod", "--event-ref", "fete-source",
            "--destination-type", "ANNUAL_CELEBRATION",
        ]
        with patch("sys.argv", argv), patch("builtins.print"), \
                patch("transfer_pilot.post", return_value={"success": True}) as post:
            main()
        post.assert_called_once_with("prod", PROMOTE_EVENT_ENDPOINT, {
            "event_ref": "fete-source", "target_type": "ANNUAL_CELEBRATION", "destination_mode": "CREATE",
            "target_string_id": "", "target_name": "", "apply": True,
        })

if __name__=="__main__":unittest.main()
